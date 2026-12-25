//! Whole-file JSON reads and atomic replacement.

use super::Outcome;
use crate::trace;
use serde_json::{Map, Value};
use std::io::{ErrorKind, Write};
use std::path::Path;

/// Read a JSON file.
///
/// Parameters: path - the file.
/// Returns: its value, or nothing when the file does not exist.
pub fn read(path: &Path) -> Outcome<Option<Value>> {
    trace!("file::read: path={}", path.display());
    let raw = match std::fs::read(path) {
        Ok(raw) => raw,
        Err(error) if error.kind() == ErrorKind::NotFound => {
            trace!("file::read: result=None");
            return Ok(None);
        }
        Err(error) => return Err(format!("cannot read {}: {error}", path.display())),
    };
    let value = serde_json::from_slice(&raw)
        .map_err(|error| format!("invalid JSON at {}: {error}", path.display()))?;
    trace!("file::read: result=<private> bytes={}", raw.len());
    Ok(Some(value))
}

/// Replace a JSON file so readers see either the old or the new contents.
///
/// Parameters: path - the file; suffix - ending of the temporary name; document - new contents.
/// Returns: unit once the data is on disk, or why the old file was kept.
pub fn replace(path: &Path, suffix: &str, document: &Map<String, Value>) -> Outcome<()> {
    trace!("file::replace: path={} suffix={suffix} document=<private>", path.display());
    let mut payload = serde_json::to_vec_pretty(document)
        .map_err(|error| format!("cannot save {}: {error}", path.display()))?;
    payload.push(b'\n');
    replace_bytes(path, suffix, &payload)?;
    trace!("file::replace: result=()");
    Ok(())
}

/// Replace a file so readers see either the old or the new contents.
///
/// Parameters: path - the file; suffix - ending of the temporary name; payload - new contents.
/// Returns: unit once the data is on disk, or why the old file was kept.
pub fn replace_bytes(path: &Path, suffix: &str, payload: &[u8]) -> Outcome<()> {
    trace!("file::replace_bytes: path={} suffix={suffix} payload=<private>", path.display());
    let describe = |error: std::io::Error| format!("cannot save {}: {error}", path.display());
    let name = path.file_name().ok_or_else(|| format!("{} has no file name", path.display()))?;
    let parent = path.parent().filter(|parent| !parent.as_os_str().is_empty());
    let parent = parent.unwrap_or(Path::new("."));
    std::fs::create_dir_all(parent).map_err(describe)?;
    let mut temporary = tempfile::Builder::new()
        .prefix(&format!(".{}.", name.to_string_lossy()))
        .suffix(suffix)
        .tempfile_in(parent)
        .map_err(describe)?;
    temporary.write_all(payload).map_err(describe)?;
    temporary.as_file().sync_all().map_err(describe)?;
    temporary.persist(path).map_err(|error| describe(error.error))?;
    trace!("file::replace_bytes: result=() bytes={}", payload.len());
    Ok(())
}
