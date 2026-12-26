//! Hashes the changed files, to notice edits made during a review.
use super::{decode_path, git, join, untracked};
use crate::trace;
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use std::io::ErrorKind;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::MetadataExt;
use std::path::Path;
use std::time::Duration;

/// The checkout to hash.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Any folder in the checkout, with one character per byte.
    path: String,
    /// Longest wait for each Git command, in seconds.
    timeout: f64,
}

/// Add one changed file to the hash.
///
/// Parameters: digest - running hash; path - file; limit - longest wait for Git.
/// Returns: unit, or why the file cannot be read.
fn add(digest: &mut Sha256, path: &Path, limit: Duration) -> Result<(), String> {
    trace!("snapshot::add: path={}", path.display());
    let explain = |error: std::io::Error| format!("{}: {error}", path.display());
    let data = match path.symlink_metadata() {
        Err(error) if matches!(error.kind(), ErrorKind::NotFound | ErrorKind::NotADirectory) => {
            digest.update(b"\0deleted");
            trace!("snapshot::add: result=deleted");
            return Ok(());
        }
        data => data.map_err(explain)?,
    };
    digest.update(format!("\0mode:{:o}\0", data.mode()));
    if data.is_symlink() {
        digest.update(path.read_link().map_err(explain)?.as_os_str().as_bytes());
    } else if data.is_file() {
        let mut file = std::fs::File::open(path).map_err(explain)?;
        std::io::copy(&mut file, digest).map_err(explain)?;
    } else if data.is_dir() {
        // A changed folder is a submodule: its commit and own changes count.
        digest.update(git::run(path, &["rev-parse", "HEAD"], limit)?);
        digest.update(git::run(path, &["status", "--porcelain"], limit)?);
    }
    trace!("snapshot::add: result=added");
    Ok(())
}

/// Answer a request for the hash of a checkout.
///
/// Parameters: request - the checkout.
/// Returns: hexadecimal hash, or what failed.
pub fn hash(request: &Request) -> Result<String, String> {
    trace!("snapshot::hash: request={request:?}");
    let result = of(&decode_path(&request.path), Duration::from_secs_f64(request.timeout));
    trace!("snapshot::hash: result={result:?}");
    result
}

/// Hash the commit and every changed file. Staging a change does not alter the hash.
///
/// Parameters: path - any folder in the checkout; limit - longest wait for each Git command.
/// Returns: hexadecimal hash, or what failed.
pub fn of(path: &Path, limit: Duration) -> Result<String, String> {
    trace!("snapshot::of: path={}", path.display());
    let mut top = git::run(path, &["rev-parse", "--show-toplevel"], limit)?;
    top.truncate(top.trim_ascii_end().len());
    let root = std::path::PathBuf::from(std::ffi::OsString::from_vec(top));
    let mut digest = Sha256::new();
    digest.update(git::run(&root, &["rev-parse", "HEAD"], limit)?.trim_ascii());
    let changed = ["diff", "--name-only", "--no-renames", "-z", "HEAD", "--"];
    let mut names: BTreeSet<Vec<u8>> =
        git::names(&git::run(&root, &changed, limit)?).into_iter().collect();
    names.extend(untracked::names(&root, limit)?);
    for name in names {
        digest.update(b"\0path\0");
        digest.update(&name);
        add(&mut digest, &join(&root, &name), limit)?;
    }
    let result = digest.finalize().iter().map(|byte| format!("{byte:02x}")).collect();
    trace!("snapshot::of: result={result}");
    Ok(result)
}
