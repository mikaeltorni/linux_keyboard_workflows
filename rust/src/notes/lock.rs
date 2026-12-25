//! Exclusive access to one document, shared with the Python application.

use super::{paths, Outcome};
use crate::trace;
use sha2::{Digest, Sha256};
use std::fs::{self, DirBuilder, File, OpenOptions, Permissions};
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};

/// Holds a lock file; dropping it releases the lock.
///
/// The lock is not re-entrant: taking it twice in one process waits forever,
/// so only the outermost operation in `store` may take it.
#[derive(Debug)]
pub struct Lock {
    _file: File,
}

/// Wait for exclusive access to a notes document.
///
/// Parameters: document - path of the notes document, which need not exist.
/// Returns: the held lock, or why it could not be taken.
pub fn document(document: &Path) -> Outcome<Lock> {
    trace!("lock::document: document={}", document.display());
    let physical = paths::physical(document)?;
    let digest = Sha256::digest(physical.as_os_str().as_bytes());
    let name: String = digest.iter().map(|byte| format!("{byte:02x}")).collect();
    let root = directory().map_err(|error| format!("cannot create the notes lock folder: {error}"))?;
    let result = exclusive(&root.join(format!("{name}.lock")), 0o600);
    trace!("lock::document: result={result:?}");
    result
}

/// Wait for exclusive access to a lock file, creating it when missing.
///
/// Parameters: path - the lock file; mode - permissions for a new file.
/// Returns: the held lock, or why it could not be taken.
pub fn exclusive(path: &Path, mode: u32) -> Outcome<Lock> {
    trace!("lock::exclusive: path={} mode={mode:o}", path.display());
    let describe = |error| format!("cannot lock {}: {error}", path.display());
    let file =
        OpenOptions::new().append(true).create(true).mode(mode).open(path).map_err(describe)?;
    loop {
        // SAFETY: the descriptor belongs to `file`, which outlives the call.
        if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX) } == 0 {
            break;
        }
        let error = std::io::Error::last_os_error();
        if error.kind() != std::io::ErrorKind::Interrupted {
            return Err(describe(error));
        }
    }
    trace!("lock::exclusive: result=held");
    Ok(Lock { _file: file })
}

/// Create the private folder holding notes locks.
///
/// Parameters: none.
/// Returns: the folder the Python application also uses.
fn directory() -> std::io::Result<PathBuf> {
    trace!("lock::directory: parameters=none");
    let configured = std::env::var("XDG_RUNTIME_DIR").unwrap_or_default();
    let configured = super::text::strip(&configured);
    let base = if configured.is_empty() {
        // SAFETY: getuid has no preconditions and cannot fail.
        let user = unsafe { libc::getuid() };
        temporary().join(format!("phrase-automation-{user}"))
    } else {
        PathBuf::from(configured)
    };
    let root = base.join("phrase-automation").join("locks");
    DirBuilder::new().recursive(true).mode(0o700).create(&root)?;
    fs::set_permissions(&root, Permissions::from_mode(0o700))?;
    trace!("lock::directory: result={}", root.display());
    Ok(root)
}

/// Find the temporary folder in Python's order of preference.
///
/// Parameters: none.
/// Returns: the first configured folder that exists, or `/tmp`.
fn temporary() -> PathBuf {
    trace!("lock::temporary: parameters=none");
    let result = ["TMPDIR", "TEMP", "TMP"]
        .iter()
        .filter_map(std::env::var_os)
        .map(PathBuf::from)
        .find(|path| !path.as_os_str().is_empty() && path.is_dir())
        .unwrap_or_else(|| PathBuf::from("/tmp"));
    trace!("lock::temporary: result={}", result.display());
    result
}
