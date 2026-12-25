//! The latest archive of each source directory, shared by all archive commands.

use crate::trace;
use serde_json::{Map, Value};
use std::fs::{self, File};
use std::io;
use std::path::{Path, PathBuf};

const LOCK_NAME: &str = "latest.lock";

/// Locate the cache index.
///
/// Parameters: none; reads `XDG_CACHE_HOME` and `HOME`.
/// Returns: the JSON index path.
pub fn index_path() -> PathBuf {
    trace!("index_path: parameters=none");
    let base = std::env::var_os("XDG_CACHE_HOME")
        .filter(|value| !value.is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(|| {
            PathBuf::from(std::env::var_os("HOME").unwrap_or_default()).join(".cache")
        });
    let path = base
        .join("phrase-automation")
        .join("fast_latest_archive.json");
    trace!("index_path: path={}", path.display());
    path
}

/// Locate the directory holding locks and partial-backup checkpoints.
///
/// Parameters: index - JSON index path.
/// Returns: the bookkeeping directory beside the index.
pub fn state_directory(index: &Path) -> PathBuf {
    trace!("state_directory: index={}", index.display());
    let directory = index.with_file_name("zip-partial");
    trace!("state_directory: directory={}", directory.display());
    directory
}

/// Take an exclusive lock that ends when the returned file is closed.
///
/// Parameters: path - lock file, created when missing.
/// Returns: the held lock file or the failed operation's error.
pub fn lock(path: &Path) -> io::Result<File> {
    use std::os::fd::AsRawFd;
    trace!("lock: path={}", path.display());
    let file = File::options().append(true).create(true).open(path)?;
    // SAFETY: the descriptor belongs to `file`, which outlives the call.
    while unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX) } != 0 {
        let error = io::Error::last_os_error();
        if error.kind() != io::ErrorKind::Interrupted {
            return Err(error);
        }
    }
    trace!("lock: held");
    Ok(file)
}

/// Read the index, treating a missing or damaged file as empty.
///
/// Parameters: index - JSON index path.
/// Returns: archive paths keyed by source directory.
fn read(index: &Path) -> Map<String, Value> {
    trace!("read: index={}", index.display());
    let entries = fs::read(index)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default();
    trace!("read: entries={entries:?}");
    entries
}

/// Look up the archive made last for a directory.
///
/// Parameters: source - resolved source directory.
/// Returns: the recorded path, which may no longer exist, or None.
pub fn latest(source: &Path) -> Option<PathBuf> {
    trace!("latest: source={}", source.display());
    let path = read(&index_path())
        .get(&*source.to_string_lossy())
        .and_then(Value::as_str)
        .filter(|path| !path.is_empty())
        .map(PathBuf::from);
    trace!("latest: path={path:?}");
    path
}

/// Remember an archive without letting a cache problem fail the finished backup.
///
/// Parameters: source - resolved source directory; archive - finished file.
/// Returns: nothing; problems are reported on stderr.
pub fn record(source: &Path, archive: &Path) {
    trace!(
        "record: source={}, archive={}",
        source.display(),
        archive.display()
    );
    if let Err(error) = write_entry(source, archive) {
        eprintln!("pa: could not remember the latest archive: {error}");
    }
    trace!("record: result=()");
}

/// Update one index entry under the shared lock.
///
/// Parameters: source - resolved source directory; archive - finished file.
/// Returns: unit or the failed operation's error.
fn write_entry(source: &Path, archive: &Path) -> io::Result<()> {
    trace!(
        "write_entry: source={}, archive={}",
        source.display(),
        archive.display()
    );
    let index = index_path();
    let state = state_directory(&index);
    fs::create_dir_all(&state)?;
    let _lock = lock(&state.join(LOCK_NAME))?;
    let mut entries = read(&index);
    entries.insert(
        source.to_string_lossy().into_owned(),
        archive.to_string_lossy().into(),
    );
    // Written in place: a rename would change the cache folder, which a partial backup
    // of a source containing it would then see as an edit.
    fs::write(&index, serde_json::to_string_pretty(&entries)?)?;
    trace!("write_entry: result=()");
    Ok(())
}

/// Replace a file in one step so readers never see partial content.
///
/// Parameters: path - destination; text - complete new content.
/// Returns: unit or the failed operation's error.
pub fn replace(path: &Path, text: &str) -> io::Result<()> {
    trace!("replace: path={}, length={}", path.display(), text.len());
    let pending = path.with_extension("tmp");
    fs::write(&pending, text)?;
    fs::rename(&pending, path)?;
    trace!("replace: result=()");
    Ok(())
}
