//! Archive names: `<YYYY-MM-DD_HH-MM-SS>-<folder>[-copy...].7z`.

use crate::trace;
use std::ffi::{OsStr, OsString};
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};

const STAMP_SHAPE: &[u8] = b"dddd-dd-dd_dd-dd-dd";

/// Return the name of the archived folder.
///
/// Parameters: source - resolved source directory.
/// Returns: its last path component, empty for the filesystem root.
pub fn folder_name(source: &Path) -> &OsStr {
    trace!("folder_name: source={}", source.display());
    let name = source.file_name().unwrap_or_default();
    trace!("folder_name: name={name:?}");
    name
}

/// Format the current local time so names sort chronologically.
///
/// Parameters: none.
/// Returns: the timestamp, or an error when local time is unavailable.
fn timestamp() -> Result<String, String> {
    trace!("timestamp: parameters=none");
    // SAFETY: both calls receive valid pointers, and `parts` is read only after
    // localtime_r reports success.
    let parts = unsafe {
        let now = libc::time(std::ptr::null_mut());
        let mut parts: libc::tm = std::mem::zeroed();
        if libc::localtime_r(&now, &mut parts).is_null() {
            return Err("could not read the local time".into());
        }
        parts
    };
    let stamp = format!(
        "{:04}-{:02}-{:02}_{:02}-{:02}-{:02}",
        parts.tm_year + 1900,
        parts.tm_mon + 1,
        parts.tm_mday,
        parts.tm_hour,
        parts.tm_min,
        parts.tm_sec
    );
    trace!("timestamp: stamp={stamp}");
    Ok(stamp)
}

/// Choose an unused archive path, appending `-copy` until one is free.
///
/// Parameters: parent - destination directory; source - resolved source directory.
/// Returns: the free path, or an error when local time is unavailable.
pub fn free_path(parent: &Path, source: &Path) -> Result<PathBuf, String> {
    trace!(
        "free_path: parent={}, source={}",
        parent.display(),
        source.display()
    );
    let mut stem = OsString::from(timestamp()?);
    stem.push("-");
    stem.push(folder_name(source));
    let path = loop {
        let mut name = stem.clone();
        name.push(".7z");
        let path = parent.join(name);
        // A dangling symlink also occupies the name.
        if path.symlink_metadata().is_err() {
            break path;
        }
        stem.push("-copy");
    };
    trace!("free_path: path={}", path.display());
    Ok(path)
}

/// List archives of this folder, oldest first.
///
/// Parameters: parent - directory to search; source - resolved source directory.
/// Returns: matching paths sorted by name, or an error when it cannot be read.
pub fn existing(parent: &Path, source: &Path) -> Result<Vec<PathBuf>, String> {
    trace!(
        "existing: parent={}, source={}",
        parent.display(),
        source.display()
    );
    let describe = |error| format!("could not read {}: {error}", parent.display());
    let mut paths = Vec::new();
    for entry in parent.read_dir().map_err(describe)? {
        let path = entry.map_err(describe)?.path();
        if path.is_file() && is_archive_of(folder_name(&path), folder_name(source)) {
            paths.push(path);
        }
    }
    paths.sort();
    trace!("existing: paths={paths:?}");
    Ok(paths)
}

/// Test whether a file name is an archive of one folder.
///
/// Parameters: file - candidate file name; folder - archived folder name.
/// Returns: true only for this folder's timestamped names and their copies.
fn is_archive_of(file: &OsStr, folder: &OsStr) -> bool {
    trace!("is_archive_of: file={file:?}, folder={folder:?}");
    let matches = strip_archive_name(file.as_bytes(), folder.as_bytes()).is_some();
    trace!("is_archive_of: matches={matches}");
    matches
}

/// Consume a complete archive name.
///
/// Parameters: file - candidate name bytes; folder - archived folder name bytes.
/// Returns: Some when every part matches, otherwise None.
fn strip_archive_name(file: &[u8], folder: &[u8]) -> Option<()> {
    trace!("strip_archive_name: file={file:?}, folder={folder:?}");
    let (stamp, rest) = file.split_at_checked(STAMP_SHAPE.len())?;
    let stamped = stamp
        .iter()
        .zip(STAMP_SHAPE)
        .all(|(byte, shape)| match shape {
            b'd' => byte.is_ascii_digit(),
            literal => byte == literal,
        });
    let mut copies = rest
        .strip_prefix(b"-")?
        .strip_prefix(folder)?
        .strip_suffix(b".7z")?;
    while let Some(rest) = copies.strip_prefix(b"-copy") {
        copies = rest;
    }
    let result = (stamped && copies.is_empty()).then_some(());
    trace!("strip_archive_name: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::is_archive_of;
    use std::ffi::OsStr;

    /// Match only this folder's timestamped archives.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn matches_only_own_archives() {
        println!("parameters=none");
        for (name, expected) in [
            ("2026-01-01_00-00-00-notes.7z", true),
            ("2026-01-01_00-00-00-notes-copy.7z", true),
            ("2026-01-01_00-00-00-notes-copy-copy.7z", true),
            ("2026-01-01_00-00-00-other.7z", false),
            ("2026-01-01_00-00-00-notes-old.7z", false),
            ("2026-01-01_00-00-00-notes.7z.tmp", false),
            ("2026-01-01T00-00-00-notes.7z", false),
            ("notes.7z", false),
            ("readme.txt", false),
        ] {
            let actual = is_archive_of(OsStr::new(name), OsStr::new("notes"));
            assert_eq!(actual, expected, "{name}");
        }
        println!("None");
    }
}
