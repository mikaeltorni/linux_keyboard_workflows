//! Reverses one committed file of a review with a new commit.
use super::commit::COMMIT_LIMIT;
use super::{decode_path, git, snapshot};
use crate::trace;
use serde::Deserialize;
use std::collections::BTreeSet;
use std::ffi::{OsStr, OsString};
use std::io::Write;
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::time::Duration;

/// The file to reverse, and the state in which it was shown.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    root: String,
    branch: String,
    /// Commit checked out during the review.
    head: String,
    /// Commit before the reviewed range.
    base: String,
    /// Hash of the review: the range itself or the files on disk.
    snapshot: String,
    /// The file, and its old name after a rename, with one character per byte.
    paths: Vec<String>,
    /// Longest wait for each Git command except the commit, in seconds.
    timeout: f64,
}

/// Run Git on exact names, so that `*` in a name is not a pattern.
///
/// Parameters: root - checkout; arguments - operands; paths - names; limit - longest wait.
/// Returns: standard output, or what Git reported.
fn on_paths(root: &Path, arguments: &[&str], paths: &[OsString], limit: Duration) -> Result<Vec<u8>, String> {
    trace!("decline::on_paths: arguments={arguments:?} paths={paths:?}");
    let mut operands = vec![OsStr::new("--literal-pathspecs")];
    operands.extend(arguments.iter().map(OsStr::new));
    operands.push(OsStr::new("--"));
    operands.extend(paths.iter().map(OsString::as_os_str));
    let result = git::run(root, &operands, limit);
    trace!("decline::on_paths: result={:?}", result.as_ref().map(Vec::len));
    result
}

/// Check that the checkout is still as shown and the file has no other changes.
///
/// Parameters: request - reviewed file; root - checkout; paths - names; limit - longest wait.
/// Returns: unit, or why the file cannot be declined.
fn require_target(request: &Request, root: &Path, paths: &[OsString], limit: Duration) -> Result<(), String> {
    trace!("decline::require_target: root={}", root.display());
    let Request { branch, head, base, .. } = request;
    let current = git::word(root, &["branch", "--show-current"], limit)?;
    if current.is_empty() || current != *branch || git::word(root, &["rev-parse", "HEAD"], limit)? != *head {
        return Err("The checkout changed. Reopen review.".into());
    }
    if request.snapshot != format!("{base}:{head}") && request.snapshot != snapshot::of(root, limit)? {
        return Err("The reviewed revision changed. Reopen review.".into());
    }
    let changed = on_paths(root, &["diff", "--no-renames", "--name-only", "-z", base, head], paths, limit)?;
    let changed: BTreeSet<Vec<u8>> = git::names(&changed).into_iter().collect();
    if changed != paths.iter().map(|path| path.as_bytes().to_vec()).collect() {
        return Err("The selection is not a single committed file change.".into());
    }
    if !on_paths(root, &["status", "--porcelain", "--ignored"], paths, limit)?.is_empty() {
        return Err("The selected file has local changes.".into());
    }
    trace!("decline::require_target: result=()");
    Ok(())
}

/// Restore the file as it was before the range, and commit only that.
///
/// Parameters: request - reviewed file.
/// Returns: unit, or what failed; a failed commit leaves the file as it was.
pub fn file(request: &Request) -> Result<(), String> {
    trace!("decline::file: request={request:?}");
    let limit = Duration::from_secs_f64(request.timeout);
    let root = decode_path(&request.root);
    let paths: Vec<OsString> = request.paths.iter().map(|path| decode_path(path).into_os_string()).collect();
    let name = paths.last().ok_or("No file is selected.")?.to_string_lossy().into_owned();
    require_target(request, &root, &paths, limit)?;
    let range = [
        "diff", "--binary", "--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
        "--src-prefix=a/", "--dst-prefix=b/", &request.head, &request.base,
    ];
    let mut patch = tempfile::NamedTempFile::new().map_err(|error| error.to_string())?;
    patch.write_all(&on_paths(&root, &range, &paths, limit)?).map_err(|error| error.to_string())?;
    let apply = |options: &[&str]| {
        let mut operands: Vec<&OsStr> =
            ["apply", "--index", "--whitespace=nowarn"].iter().chain(options).map(OsStr::new).collect();
        operands.push(patch.path().as_os_str());
        git::run(&root, &operands, limit)
    };
    apply(&[])?;
    let message = format!("revert: decline {name} from review");
    if let Err(error) = on_paths(&root, &["commit", "--only", "-m", &message], &paths, COMMIT_LIMIT) {
        // A slow hook can time out after the commit exists. Undoing the file then would leave a new change.
        if git::word(&root, &["rev-parse", "HEAD"], limit)? != request.head {
            return Err(error);
        }
        apply(&["--reverse"]).map_err(|undo| format!("{error}; the file could not be restored: {undo}"))?;
        return Err(error);
    }
    trace!("decline::file: result=()");
    Ok(())
}
