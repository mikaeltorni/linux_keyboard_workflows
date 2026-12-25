//! Private timestamped copies of the notes, made before a requested change.

use super::{instant, Outcome};
use crate::trace;
use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::path::{Path, PathBuf};

/// Copy the notes to the private backup folder.
///
/// Parameters: document - the notes, locked by the caller.
/// Returns: path of the copy, or why it could not be made.
pub fn create(document: &Path) -> Outcome<PathBuf> {
    trace!("backup::create: document={}", document.display());
    let describe = |error: std::io::Error| format!("cannot back up {}: {error}", document.display());
    let variable = |name: &str| std::env::var_os(name).map(PathBuf::from).unwrap_or_default();
    let state = std::env::var_os("XDG_STATE_HOME").map(PathBuf::from);
    let state = state.unwrap_or_else(|| variable("HOME").join(".local/state"));
    let folder = state.join("phrase-automation/note-backups");
    std::fs::DirBuilder::new().recursive(true).mode(0o700).create(&folder).map_err(describe)?;
    let private = |path: &Path, mode| std::fs::set_permissions(path, PermissionsExt::from_mode(mode));
    private(&folder, 0o700).map_err(describe)?;
    // 2030-01-01T08:00:00.000001+00:00 becomes 20300101T080000.000001Z.
    let moment = instant::format_utc(instant::now());
    let stamp: String = moment[..26].chars().filter(|character| !"-:".contains(*character)).collect();
    let result = folder.join(format!("notes-{stamp}Z.json"));
    std::fs::copy(document, &result).map_err(describe)?;
    private(&result, 0o600).map_err(describe)?;
    trace!("backup::create: result={}", result.display());
    Ok(result)
}
