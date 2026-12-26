//! Agent Command Center's records on disk, read again only after a change.

use super::row::{Row, rows};
use crate::trace;
use serde::de::{Deserialize, Deserializer, MapAccess, Visitor};
use serde_json::value::RawValue;
use serde_json::{Value, json};
use std::collections::{BTreeSet, HashMap};
use std::fmt;
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

/// Identity, size and times of a file, which change with its content.
type Signature = (u64, u64, i64, i64, i64, i64);

/// Old and current names of the launch settings that link a session to a note.
const RENAMED: [(&str, &str); 2] = [
    ("PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID", "KBW_IN_PROGRESS_NOTE_ID"),
    ("PHRASE_AUTOMATION_NOTES_FILE", "KBW_NOTES_FILE"),
];

/// Records of one file, typed and as written.
#[derive(Debug, Default)]
pub struct Records {
    /// Differs between any two versions read from disk.
    pub version: u64,
    pub rows: Vec<Row>,
    written: Vec<Box<RawValue>>,
}

/// The values of an object, in file order.
struct Entries(Vec<Box<RawValue>>);

/// Reads the values of an object.
struct EntriesVisitor;

impl<'de> Visitor<'de> for EntriesVisitor {
    type Value = Entries;

    /// Describe what is accepted.
    ///
    /// Parameters: self - visitor; out - destination.
    /// Returns: the write result.
    fn expecting(&self, out: &mut fmt::Formatter) -> fmt::Result {
        out.write_str("records by id")
    }

    /// Collect the values.
    ///
    /// Parameters: self - visitor; map - input.
    /// Returns: the values, or the reading error.
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Entries, A::Error> {
        let mut result = Vec::new();
        while let Some((_, value)) = map.next_entry::<String, Box<RawValue>>()? {
            // Only objects are records.
            if value.get().starts_with('{') {
                result.push(value);
            }
        }
        Ok(Entries(result))
    }
}

impl<'de> Deserialize<'de> for Entries {
    /// Read the values of an object.
    ///
    /// Parameters: input - serialized object.
    /// Returns: the values, or the reading error.
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        input.deserialize_map(EntriesVisitor)
    }
}

/// Read the tracked agents.
///
/// Parameters: folder - tracker state folder.
/// Returns: the agents, none when the file is missing or unusable.
pub fn agents(folder: &Path) -> Arc<Records> {
    load(&folder.join("state.json"), "agents")
}

/// Read the saved sessions.
///
/// Parameters: folder - tracker state folder.
/// Returns: the sessions, none when the file is missing or unusable.
pub fn sessions(folder: &Path) -> Arc<Records> {
    load(&folder.join("sessions/registry.json"), "sessions")
}

/// Return a file's records, from memory while the file is unchanged.
///
/// Parameters: path - JSON file; field - object that holds the records.
/// Returns: the records.
fn load(path: &Path, field: &str) -> Arc<Records> {
    static KNOWN: OnceLock<Mutex<HashMap<PathBuf, (Signature, Arc<Records>)>>> = OnceLock::new();
    trace!("source::load: path={} field={field}", path.display());
    let Some(signature) = signature(path) else {
        trace!("source::load: result=missing");
        return Arc::default();
    };
    let known = KNOWN.get_or_init(Mutex::default);
    let kept = known.lock().unwrap_or_else(|error| error.into_inner()).get(path).cloned();
    if let Some((_, records)) = kept.filter(|kept| kept.0 == signature) {
        trace!("source::load: result=unchanged");
        return records;
    }
    // The signature is older than the text, so a write in between is read next time.
    let records = Arc::new(read(path, field).unwrap_or_default());
    known.lock().unwrap_or_else(|error| error.into_inner()).insert(path.to_owned(), (signature, records.clone()));
    trace!("source::load: result={}", records.rows.len());
    records
}

/// Read what identifies a file's current content.
///
/// Parameters: path - file.
/// Returns: its signature, or nothing when it cannot be read.
fn signature(path: &Path) -> Option<Signature> {
    let data = std::fs::metadata(path).ok()?;
    let result = (data.ino(), data.size(), data.mtime(), data.mtime_nsec(), data.ctime(), data.ctime_nsec());
    trace!("source::signature: path={} result={result:?}", path.display());
    Some(result)
}

/// Decode a file's records.
///
/// Parameters: path - JSON file; field - object that holds the records.
/// Returns: the records, or nothing when the file is unusable.
fn read(path: &Path, field: &str) -> Option<Records> {
    static VERSION: AtomicU64 = AtomicU64::new(1);
    trace!("source::read: path={} field={field}", path.display());
    let text = std::fs::read_to_string(path).ok()?;
    let mut fields: HashMap<String, &RawValue> = serde_json::from_str(&text).ok()?;
    let written = serde_json::from_str::<Entries>(fields.remove(field)?.get()).ok()?.0;
    let rows = written.iter().map(|text| serde_json::from_str(text.get()).unwrap_or_default()).collect();
    trace!("source::read: result={}", written.len());
    Some(Records { version: VERSION.fetch_add(1, Ordering::Relaxed), rows, written })
}

/// Records given by the caller, or else read from disk.
///
/// Parameters: given - decoded records; read - reads them from disk.
/// Returns: the typed records.
pub fn given_or(given: Option<Vec<Value>>, read: impl FnOnce() -> Arc<Records>) -> Arc<Records> {
    trace!("source::given_or: given={}", given.is_some());
    let result = given.map_or_else(read, |values| Arc::new(Records { version: 0, rows: rows(values), written: Vec::new() }));
    trace!("source::given_or: result={}", result.rows.len());
    result
}

/// Collect the records whose complete content other code needs.
///
/// Parameters: folder - tracker state folder; live - running terminals.
/// Returns: every agent, the sessions with a live terminal, and all notes that sessions name.
pub fn details(folder: &Path, live: &BTreeSet<String>) -> Result<Value, String> {
    trace!("source::details: folder={} live={}", folder.display(), live.len());
    let (agents, sessions) = (agents(folder), sessions(folder));
    let open = sessions.rows.iter().zip(&sessions.written).filter(|(row, _)| live.contains(row.tmux_name.get()));
    let open: Result<Vec<Value>, _> = open.map(|(_, text)| serde_json::from_str(text.get()).map(renamed)).collect();
    let notes: BTreeSet<&str> = sessions.rows.iter().map(Row::session_note).filter(|note| !note.is_empty()).collect();
    let tracked: Result<Vec<Value>, _> = agents.written.iter().map(|text| serde_json::from_str(text.get())).collect();
    let failed = |error: serde_json::Error| error.to_string();
    let result = json!({
        "agents": tracked.map_err(failed)?, "sessions": open.map_err(failed)?,
        "session_notes": notes,
        "session_count": sessions.rows.len()});
    trace!("source::details: result={} notes", notes.len());
    Ok(result)
}

/// Add the current names of launch settings that an older version saved.
///
/// Parameters: session - complete saved session.
/// Returns: the session with both names.
fn renamed(mut session: Value) -> Value {
    trace!("source::renamed: id={}", session["id"]);
    if let Some(settings) = session.get_mut("launch_env").and_then(Value::as_object_mut) {
        for (old, current) in RENAMED {
            let filled = |name: &str| settings.get(name).and_then(Value::as_str).is_some_and(|text| !text.is_empty());
            if !filled(current) && filled(old) {
                settings.insert(current.to_owned(), settings[old].clone());
            }
        }
    }
    trace!("source::renamed: result={}", session["id"]);
    session
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A replaced file is read again; an unusable one holds nothing.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn follows_changes() {
        trace!("follows_changes: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("sessions/registry.json");
        std::fs::create_dir(path.parent().unwrap()).unwrap();
        assert!(sessions(folder.path()).rows.is_empty());
        let old = r#"{"id": "s", "tmux_name": "acc-a", "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "n"}, "extra": 1.50}"#;
        std::fs::write(&path, format!(r#"{{"v": 1, "sessions": {{"s": {old}, "bad": 3}}}}"#)).unwrap();
        let first = sessions(folder.path());
        assert_eq!((first.rows.len(), first.rows[0].session_note()), (1, "n"));
        assert!(Arc::ptr_eq(&first, &sessions(folder.path())));
        let found = details(folder.path(), &BTreeSet::from(["acc-a".to_owned()])).unwrap();
        assert_eq!(found["sessions"][0]["launch_env"]["KBW_IN_PROGRESS_NOTE_ID"], "n");
        assert_eq!((found["sessions"][0]["extra"].to_string(), &found["session_notes"]), ("1.50".into(), &json!(["n"])));
        assert_eq!(details(folder.path(), &BTreeSet::new()).unwrap()["sessions"], json!([]));
        std::fs::write(&path, r#"{"sessions": []}"#).unwrap();
        assert!(sessions(folder.path()).rows.is_empty());
        trace!("follows_changes: result=()");
    }
}
