//! Reads and replaces the saved review positions.
use super::{decode_path, encode_path};
use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::ffi::OsStr;
use std::fmt::Write as _;
use std::io::{ErrorKind, Write as _};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::DirBuilderExt;
use std::path::Path;

/// One saved review. Every text holds one character per byte.
#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
pub struct Position {
    session_token: String,
    worktree_path: String,
    file_path: String,
    line_index: i64,
    reviewed_files: Vec<String>,
    visited_pages: Vec<(String, Vec<i64>)>,
    mode: String,
    branch: String,
    snapshot: String,
    review_base: String,
    page_size: i64,
    session_path: String,
    remaining_additions: i64,
    remaining_deletions: i64,
}

/// The state file to read.
#[derive(Debug, Deserialize)]
pub struct Source {
    path: String,
}

/// A position to save or remove.
#[derive(Debug, Deserialize)]
pub struct Change {
    path: String,
    position: Position,
}

/// Mark lone byte escapes, which Python writes for names that are not UTF-8.
///
/// Parameters: raw - JSON text.
/// Returns: JSON where each such byte is a zero character and the byte's value.
pub fn mark_bytes(raw: &str) -> String {
    trace!("position::mark_bytes: raw={}", raw.len());
    let mut result = String::with_capacity(raw.len());
    let mut rest = raw;
    while let Some(start) = rest.find('\\') {
        result.push_str(&rest[..start]);
        rest = &rest[start..];
        let code = |from: usize| {
            let digits = rest.get(from..from + 6)?.strip_prefix("\\u")?;
            u32::from_str_radix(digits, 16).ok()
        };
        let length = match code(0) {
            Some(byte @ 0xdc80..=0xdcff) => {
                write!(result, "\\u0000\\u{:04x}", byte - 0xdc00).expect("text accepts writes");
                rest = &rest[6..];
                continue;
            }
            Some(0xd800..=0xdbff) if code(6).is_some() => 12,
            Some(_) => 6,
            None => 1 + rest[1..].chars().next().map_or(0, char::len_utf8),
        };
        result.push_str(&rest[..length]);
        rest = &rest[length..];
    }
    result.push_str(rest);
    trace!("position::mark_bytes: result={}", result.len());
    result
}

/// Turn marked JSON text into one character per byte.
///
/// Parameters: text - text from `mark_bytes`.
/// Returns: the text form.
pub fn to_wire(text: &str) -> String {
    trace!("position::to_wire: text={}", text.len());
    let mut bytes = Vec::with_capacity(text.len());
    let mut letters = text.chars().peekable();
    while let Some(letter) = letters.next() {
        if letter == '\0' {
            if let Some(byte) = letters.next_if(|next| ('\u{80}'..='\u{ff}').contains(next)) {
                bytes.push(byte as u8);
                continue;
            }
        }
        bytes.extend(letter.encode_utf8(&mut [0; 4]).as_bytes());
    }
    let result = encode_path(&bytes);
    trace!("position::to_wire: result={}", result.len());
    result
}

/// Read a simple value as text, as Python's `str` does.
///
/// Parameters: value - JSON value.
/// Returns: the text, or nothing for a list or object.
pub fn text(value: &Value) -> Option<String> {
    trace!("position::text: value=private");
    let result = match value {
        Value::String(text) => Some(to_wire(text)),
        Value::Number(number) => Some(number.to_string()),
        Value::Bool(true) => Some("True".into()),
        Value::Bool(false) => Some("False".into()),
        Value::Null => Some("None".into()),
        _ => None,
    };
    trace!("position::text: result={}", result.is_some());
    result
}

/// Read a value as a count of zero or more, as Python's `int` does.
///
/// Parameters: value - JSON value.
/// Returns: the count, or nothing when it is not a number.
pub fn count(value: &Value) -> Option<i64> {
    trace!("position::count: value=private");
    let result = match value {
        Value::Bool(set) => Some(i64::from(*set)),
        Value::Number(number) => number
            .as_i64()
            .or_else(|| number.as_f64().filter(|size| size.is_finite()).map(|size| size as i64)),
        Value::String(text) => text.trim().parse().ok(),
        _ => None,
    };
    let result = result.map(|size: i64| size.max(0));
    trace!("position::count: result={result:?}");
    result
}

/// Decide whether Python treats a value as empty.
///
/// Parameters: value - JSON value.
/// Returns: whether the default replaces it.
pub fn is_blank(value: &Value) -> bool {
    trace!("position::is_blank: value=private");
    let result = match value {
        Value::Null | Value::Bool(false) => true,
        Value::String(text) => text.is_empty(),
        Value::Number(number) => number.as_f64() == Some(0.0),
        Value::Array(items) => items.is_empty(),
        Value::Object(items) => items.is_empty(),
        Value::Bool(true) => false,
    };
    trace!("position::is_blank: result={result}");
    result
}

/// Read one saved record.
///
/// Parameters: value - untrusted JSON record.
/// Returns: the position, or nothing when the record is malformed.
fn decode(value: &Value) -> Option<Position> {
    trace!("position::decode: value=private");
    let record: &Map<String, Value> = value.as_object()?;
    let field = |name: &str| record.get(name).filter(|value| !is_blank(value));
    let words = |name: &str| field(name).map_or(Some(String::new()), text);
    let number = |name: &str| field(name).map_or(Some(0), count);
    let list = |name: &str| record.get(name).map_or(Some(&[][..]), |items| items.as_array().map(Vec::as_slice));
    let worktree_path = to_wire(record.get("worktree_path")?.as_str()?);
    if worktree_path.is_empty() || worktree_path.contains('\0') {
        return None;
    }
    let mut visited_pages = Vec::new();
    for item in list("visited_pages")? {
        if let Some([name, Value::Array(pages)]) = item.as_array().map(Vec::as_slice) {
            visited_pages.push((text(name)?, pages.iter().map(count).collect::<Option<_>>()?));
        }
    }
    let result = Position {
        session_token: words("session_token")?,
        worktree_path,
        file_path: words("file_path")?,
        line_index: number("line_index")?,
        reviewed_files: list("reviewed_files")?.iter().map(text).collect::<Option<_>>()?,
        visited_pages,
        mode: words("mode")?,
        branch: words("branch")?,
        snapshot: words("snapshot")?,
        review_base: words("review_base")?,
        page_size: number("page_size")?,
        session_path: words("session_path")?,
        remaining_additions: number("remaining_additions")?,
        remaining_deletions: number("remaining_deletions")?,
    };
    trace!("position::decode: result=private");
    Some(result)
}

/// Read every valid position, newest first.
///
/// Parameters: path - state file.
/// Returns: the positions, or none when the file is missing or unreadable.
fn read(path: &Path) -> Vec<Position> {
    trace!("position::read: path={}", path.display());
    let raw = std::fs::read_to_string(path).unwrap_or_default();
    let result = match serde_json::from_str(&mark_bytes(&raw)) {
        Ok(Value::Array(records)) => records.iter().filter_map(decode).collect(),
        Ok(record) => decode(&record).into_iter().collect(),
        Err(_) => Vec::new(),
    };
    trace!("position::read: result={}", result.len());
    result
}

/// Write text as Python's ASCII JSON.
///
/// Parameters: text - one character per byte.
/// Returns: the quoted text.
fn quote(text: &str) -> String {
    trace!("position::quote: text={}", text.len());
    let path = decode_path(text);
    let mut result = String::from("\"");
    for chunk in path.as_os_str().as_bytes().utf8_chunks() {
        for letter in chunk.valid().chars() {
            match letter {
                '"' => result.push_str("\\\""),
                '\\' => result.push_str("\\\\"),
                '\n' => result.push_str("\\n"),
                '\r' => result.push_str("\\r"),
                '\t' => result.push_str("\\t"),
                '\u{8}' => result.push_str("\\b"),
                '\u{c}' => result.push_str("\\f"),
                ' '..='~' => result.push(letter),
                _ => {
                    for unit in letter.encode_utf16(&mut [0; 2]) {
                        write!(result, "\\u{unit:04x}").expect("text accepts writes");
                    }
                }
            }
        }
        for byte in chunk.invalid() {
            write!(result, "\\udc{byte:02x}").expect("text accepts writes");
        }
    }
    result.push('"');
    trace!("position::quote: result={}", result.len());
    result
}

/// Write one position in the saved format.
///
/// Parameters: item - position.
/// Returns: the JSON object.
fn render(item: &Position) -> String {
    trace!("position::render: item=private");
    let files: Vec<_> = item.reviewed_files.iter().map(|name| quote(name)).collect();
    let pages: Vec<_> = item
        .visited_pages
        .iter()
        // The debug form of a number list is already Python's list format.
        .map(|(name, pages)| format!("[{}, {pages:?}]", quote(name)))
        .collect();
    let fields = [
        ("session_token", quote(&item.session_token)),
        ("worktree_path", quote(&item.worktree_path)),
        ("file_path", quote(&item.file_path)),
        ("line_index", item.line_index.to_string()),
        ("reviewed_files", format!("[{}]", files.join(", "))),
        ("visited_pages", format!("[{}]", pages.join(", "))),
        ("mode", quote(&item.mode)),
        ("branch", quote(&item.branch)),
        ("snapshot", quote(&item.snapshot)),
        ("review_base", quote(&item.review_base)),
        ("page_size", item.page_size.to_string()),
        ("session_path", quote(&item.session_path)),
        ("remaining_additions", item.remaining_additions.to_string()),
        ("remaining_deletions", item.remaining_deletions.to_string()),
    ];
    let fields = fields.map(|(name, value)| format!("\"{name}\": {value}"));
    let result = format!("{{{}}}", fields.join(", "));
    trace!("position::render: result={}", result.len());
    result
}

/// Replace the state file in one step, or remove it when nothing is left.
///
/// Parameters: path - state file; items - positions, newest first.
/// Returns: unit, or why the old file was kept.
fn write(path: &Path, items: &[Position]) -> std::io::Result<()> {
    trace!("position::write: path={} items={}", path.display(), items.len());
    if items.is_empty() {
        match std::fs::remove_file(path) {
            Err(error) if error.kind() != ErrorKind::NotFound => return Err(error),
            _ => {}
        }
    } else {
        let folder = path.parent().filter(|folder| *folder != Path::new("")).unwrap_or(Path::new("."));
        if !folder.is_dir() {
            if let Some(above) = folder.parent().filter(|above| *above != Path::new("")) {
                std::fs::create_dir_all(above)?;
            }
            // Only the last folder is private, as before.
            match std::fs::DirBuilder::new().mode(0o700).create(folder) {
                Err(error) if error.kind() != ErrorKind::AlreadyExists => return Err(error),
                _ => {}
            }
        }
        let records: Vec<_> = items.iter().map(render).collect();
        let mut temporary = tempfile::Builder::new().prefix(OsStr::new("tmp")).tempfile_in(folder)?;
        temporary.write_all(format!("[{}]", records.join(", ")).as_bytes())?;
        temporary.persist(path).map_err(|error| error.error)?;
    }
    trace!("position::write: result=()");
    Ok(())
}

/// Decide whether a new position replaces a saved one.
///
/// Parameters: saved - stored position; current - new position.
/// Returns: whether both describe the same review.
fn is_same(saved: &Position, current: &Position) -> bool {
    trace!("position::is_same: positions=private");
    let result = saved.worktree_path == current.worktree_path
        && (saved.mode == current.mode || saved.mode.is_empty() && current.mode != "push")
        && (current.mode != "push" || saved.branch == current.branch);
    trace!("position::is_same: result={result}");
    result
}

/// List the saved positions.
///
/// Parameters: request - state file.
/// Returns: positions, newest first.
pub fn list(request: &Source) -> Vec<Position> {
    trace!("position::list: request={request:?}");
    let result = read(&decode_path(&request.path));
    trace!("position::list: result={}", result.len());
    result
}

/// Put a position first, replacing the same review. The caller holds the lock.
///
/// Parameters: request - state file and position.
/// Returns: unit, or why it was not saved.
pub fn save(request: &Change) -> Result<(), String> {
    trace!("position::save: path={}", request.path);
    let path = decode_path(&request.path);
    let mut items = read(&path);
    items.retain(|item| !is_same(item, &request.position));
    items.insert(0, request.position.clone());
    write(&path, &items).map_err(|error| format!("{error}: {}", path.display()))?;
    trace!("position::save: result=()");
    Ok(())
}

/// Remove a finished review. The caller holds the lock.
///
/// Parameters: request - state file and position.
/// Returns: unit, or why the file was not changed.
pub fn discard(request: &Change) -> Result<(), String> {
    trace!("position::discard: path={}", request.path);
    let path = decode_path(&request.path);
    let mut items = read(&path);
    let before = items.len();
    items.retain(|item| !is_same(item, &request.position));
    if items.len() != before {
        write(&path, &items).map_err(|error| format!("{error}: {}", path.display()))?;
    }
    trace!("position::discard: result=()");
    Ok(())
}
