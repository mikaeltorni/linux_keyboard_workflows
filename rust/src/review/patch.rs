//! Turns a Git patch into numbered display lines.
use crate::trace;
use serde::Serialize;

/// Shown instead of the contents of a deleted file.
const DELETED_NOTICE: &str = "FILE DELETED — THIS FILE DOES NOT EXIST ANYMORE.";

/// One display line: its kind, text, old line number and new line number.
#[derive(Clone, Debug, PartialEq)]
pub struct Line(pub &'static str, pub String, pub Option<usize>, pub Option<usize>);

/// One changed file.
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct File {
    /// Current name.
    #[serde(serialize_with = "write_path")]
    pub path: Vec<u8>,
    /// Name before a rename, or `/dev/null` for a new file.
    #[serde(serialize_with = "write_path")]
    pub old_path: Vec<u8>,
    pub status: &'static str,
    #[serde(serialize_with = "write_lines")]
    pub lines: Vec<Line>,
    pub additions: usize,
    pub deletions: usize,
    pub binary: bool,
}

/// Write a file name into a reply.
///
/// Parameters: path - name bytes; serializer - reply writer.
/// Returns: the writer's result.
fn write_path<S: serde::Serializer>(path: &[u8], serializer: S) -> Result<S::Ok, S::Error> {
    trace!("write_path: path={}", path.len());
    let result = serializer.serialize_str(&super::encode_path(path));
    trace!("write_path: result={}", result.is_ok());
    result
}

/// Write display lines as four columns, which Python reads much faster than one list per line.
///
/// Parameters: lines - display lines; serializer - reply writer.
/// Returns: the writer's result.
fn write_lines<S: serde::Serializer>(lines: &[Line], serializer: S) -> Result<S::Ok, S::Error> {
    trace!("write_lines: lines={}", lines.len());
    let kinds: Vec<&str> = lines.iter().map(|line| line.0).collect();
    // Only the target of a link can contain a line break.
    let texts: Vec<String> = lines.iter().map(|line| line.1.replace('\n', "␊")).collect();
    let column = |number: fn(&Line) -> Option<usize>| {
        let cells: Vec<String> =
            lines.iter().map(|line| number(line).map_or_else(String::new, |at| at.to_string())).collect();
        cells.join(",")
    };
    let result = (kinds.join(" "), texts.join("\n"), column(|line| line.2), column(|line| line.3)).serialize(serializer);
    trace!("write_lines: result={}", result.is_ok());
    result
}

/// Undo Git's quoting of a file name with unusual characters.
///
/// Parameters: text - plain or quoted name.
/// Returns: the name's bytes and the text after it.
fn unquote(text: &str) -> (Vec<u8>, &str) {
    trace!("unquote: text={text}");
    let Some(body) = text.strip_prefix('"') else {
        return (text.trim_end_matches('\t').as_bytes().to_vec(), "");
    };
    let bytes = body.as_bytes();
    let mut name = Vec::new();
    let mut at = 0;
    while at < bytes.len() && bytes[at] != b'"' {
        if bytes[at] != b'\\' || at + 1 >= bytes.len() {
            name.push(bytes[at]);
            at += 1;
            continue;
        }
        let octal = body.get(at + 1..at + 4).and_then(|digits| u8::from_str_radix(digits, 8).ok());
        if let Some(byte) = octal {
            name.push(byte);
            at += 4;
            continue;
        }
        name.push(match bytes[at + 1] {
            b'a' => 7,
            b'b' => 8,
            b't' => b'\t',
            b'n' => b'\n',
            b'v' => 11,
            b'f' => 12,
            b'r' => b'\r',
            other => other,
        });
        at += 2;
    }
    let rest = body.get(at + 1..).unwrap_or("").trim_start();
    trace!("unquote: result={} rest={rest}", name.len());
    (name, rest)
}

/// Remove the `a/` or `b/` that Git puts before a name.
///
/// Parameters: name - name bytes.
/// Returns: the name in the repository.
fn unprefixed(name: Vec<u8>) -> Vec<u8> {
    trace!("unprefixed: name={}", name.len());
    let result = if name.starts_with(b"a/") || name.starts_with(b"b/") { name[2..].to_vec() } else { name };
    trace!("unprefixed: result={}", result.len());
    result
}

/// Read both names from a `diff --git` line.
///
/// Parameters: text - the line after `diff --git `.
/// Returns: old and new name.
fn header(text: &str) -> (Vec<u8>, Vec<u8>) {
    trace!("header: text={text}");
    let (old, new) = if text.starts_with('"') {
        let (old, rest) = unquote(text);
        (old, unquote(rest).0)
    } else {
        // Names may contain spaces. Without a rename both halves have equal length.
        let middle = text.len() / 2;
        let equal = text.is_char_boundary(middle)
            && text[middle..].starts_with(' ')
            && text[..middle].get(2..) == text[middle + 1..].get(2..);
        let split = if equal { Some(middle) } else { text.find(" b/").or_else(|| text.find(" \"")) };
        let split = split.or_else(|| text.find(' ')).unwrap_or(text.len());
        (text[..split].as_bytes().to_vec(), unquote(text[split..].trim_start()).0)
    };
    let result = (unprefixed(old), unprefixed(new));
    trace!("header: result={} {}", result.0.len(), result.1.len());
    result
}

/// Read one side of a hunk heading, such as `-12,3`.
///
/// Parameters: text - the side; sign - its first character.
/// Returns: first line and line count.
fn side(text: &str, sign: char) -> Option<(usize, usize)> {
    trace!("side: text={text} sign={sign}");
    let numbers = text.strip_prefix(sign)?;
    let (start, count) = numbers.split_once(',').unwrap_or((numbers, "1"));
    let result = start.parse().ok().zip(count.parse().ok());
    trace!("side: result={result:?}");
    result
}

/// A file being read, with the position inside its current hunk.
struct Reader {
    file: File,
    old: usize,
    new: usize,
    old_left: usize,
    new_left: usize,
}

impl Reader {
    /// Start a file.
    ///
    /// Parameters: names - old and new name.
    /// Returns: a reader without lines.
    fn new((old_path, path): (Vec<u8>, Vec<u8>)) -> Self {
        trace!("Reader::new: old={} new={}", old_path.len(), path.len());
        let file = File {
            path,
            old_path,
            status: "modified",
            lines: Vec::new(),
            additions: 0,
            deletions: 0,
            binary: false,
        };
        let result = Self { file, old: 0, new: 0, old_left: 0, new_left: 0 };
        trace!("Reader::new: result=reader");
        result
    }

    /// Start a hunk.
    ///
    /// Parameters: self - the reader; line - the `@@` line.
    /// Returns: None.
    fn hunk(&mut self, line: &str) {
        trace!("Reader::hunk: line={line}");
        let mut words = line.split(' ').skip(1);
        let old = words.next().and_then(|word| side(word, '-'));
        let new = words.next().and_then(|word| side(word, '+'));
        if let Some(((old, old_left), (new, new_left))) = old.zip(new) {
            (self.old, self.old_left, self.new, self.new_left) = (old, old_left, new, new_left);
        }
        self.file.lines.push(Line("hunk", line.to_owned(), None, None));
        trace!("Reader::hunk: result=none");
    }

    /// Add a content line.
    ///
    /// Parameters: self - the reader; line - content with its sign.
    /// Returns: None. Lines without a sign are ignored.
    fn content(&mut self, line: &str) {
        trace!("Reader::content: bytes={}", line.len());
        let text = || line[1..].to_owned();
        match line.as_bytes().first() {
            Some(b'+') => {
                self.file.lines.push(Line("added", text(), None, Some(self.new)));
                self.file.additions += 1;
            }
            Some(b'-') => {
                self.file.lines.push(Line("removed", text(), Some(self.old), None));
                self.file.deletions += 1;
            }
            Some(b' ') => {
                self.file.lines.push(Line("context", text(), Some(self.old), Some(self.new)));
            }
            _ => return,
        }
        if !line.starts_with('+') {
            self.old += 1;
            self.old_left = self.old_left.saturating_sub(1);
        }
        if !line.starts_with('-') {
            self.new += 1;
            self.new_left = self.new_left.saturating_sub(1);
        }
        trace!("Reader::content: result=none");
    }

    /// Read the next line of the file.
    ///
    /// Parameters: self - the reader; line - patch line.
    /// Returns: None.
    fn read(&mut self, line: &str) {
        trace!("Reader::read: bytes={}", line.len());
        // Inside a hunk, `--- text` is a removed line that starts with dashes.
        let inside = self.old_left > 0 || self.new_left > 0;
        if inside && line.starts_with(['+', '-', ' ']) {
            self.content(line);
        } else if line.starts_with("new file mode ") {
            self.file.status = "added";
        } else if line.starts_with("deleted file mode ") {
            self.file.status = "deleted";
        } else if let Some(name) = line.strip_prefix("rename from ") {
            self.file.status = "renamed";
            self.file.old_path = unquote(name).0;
        } else if let Some(name) = line.strip_prefix("rename to ") {
            self.file.path = unquote(name).0;
        } else if line.starts_with("Binary files ") {
            self.file.binary = true;
        } else if let Some(name) = line.strip_prefix("--- ") {
            self.file.old_path = unprefixed(unquote(name).0);
        } else if let Some(name) = line.strip_prefix("+++ ") {
            self.file.path = unprefixed(unquote(name).0);
        } else if line.starts_with("@@ ") {
            self.hunk(line);
        } else {
            self.content(line);
        }
        trace!("Reader::read: result=none");
    }

    /// Complete the file.
    ///
    /// Parameters: self - the reader.
    /// Returns: the file, where a deletion has one notice instead of its contents.
    fn finish(mut self) -> File {
        trace!("Reader::finish: lines={}", self.file.lines.len());
        if self.file.path.is_empty() || self.file.path == b"/dev/null" {
            self.file.path = self.file.old_path.clone();
        }
        if self.file.old_path.is_empty() {
            self.file.old_path = self.file.path.clone();
        }
        if self.file.status == "deleted" {
            self.file.lines = vec![Line("deleted", DELETED_NOTICE.to_owned(), None, None)];
        }
        trace!("Reader::finish: result={}", self.file.lines.len());
        self.file
    }
}

/// Read every file of a patch.
///
/// Parameters: patch - output of `git diff`.
/// Returns: the files in patch order.
pub fn parse(patch: &str) -> Vec<File> {
    trace!("patch::parse: bytes={}", patch.len());
    let mut result = Vec::new();
    let mut reader: Option<Reader> = None;
    for line in super::lines(patch) {
        if let Some(names) = line.strip_prefix("diff --git ") {
            result.extend(reader.replace(Reader::new(header(names))).map(Reader::finish));
        } else {
            reader.get_or_insert_with(|| Reader::new(Default::default())).read(line);
        }
    }
    result.extend(reader.map(Reader::finish));
    result.retain(|file| !file.path.is_empty());
    trace!("patch::parse: result={}", result.len());
    result
}
