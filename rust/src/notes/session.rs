//! Copying between the running application's notes and the saved document.

use super::{file, lock::Lock, paths, Outcome};
use crate::trace;
use sha2::{Digest, Sha256};
use std::os::unix::ffi::OsStrExt;
use std::path::Path;

/// Direction in which the notes are copied.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Copy {
    /// From the saved document to the application's copy.
    Load,
    /// From the application's copy to the saved document.
    Save,
}

/// Copy the notes and record what both sides now share.
///
/// Parameters: _held - proof that both documents are locked; session - application's copy;
/// saved - permanent document; direction - which one is copied.
/// Returns: unit when done, or why a file could not be copied.
pub fn copy(_held: &[Lock], session: &Path, saved: &Path, direction: Copy) -> Outcome<()> {
    trace!(
        "session::copy: _held={_held:?} session={} saved={} direction={direction:?}",
        session.display(),
        saved.display()
    );
    let (source, destination) = match direction {
        Copy::Load => (saved, session),
        Copy::Save => (session, saved),
    };
    let owner = Sha256::digest(paths::physical(saved)?.as_os_str().as_bytes());
    let mut marker: Vec<u8> =
        owner.iter().flat_map(|byte| format!("{byte:02x}").into_bytes()).collect();
    if source.exists() {
        let contents = std::fs::read(source)
            .map_err(|error| format!("cannot read {}: {error}", source.display()))?;
        file::replace_bytes(destination, ".tmp", &contents)?;
        marker.extend_from_slice(&Sha256::digest(&contents));
    }
    let name = session.file_name().unwrap_or_default().to_string_lossy();
    file::replace_bytes(&session.with_file_name(format!(".{name}.baseline")), ".tmp", &marker)?;
    trace!("session::copy: result=()");
    Ok(())
}
