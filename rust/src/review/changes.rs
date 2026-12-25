//! Collects the changed files of a checkout or commit range.
use super::patch::{self, File};
use super::{decode_path, git, untracked};
use crate::trace;
use serde::Deserialize;
use std::collections::HashSet;
use std::time::Duration;

/// What to compare.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    root: String,
    /// Revisions for `git diff`; one revision compares with the files on disk.
    revisions: Vec<String>,
    /// Whether to add files that Git does not track.
    untracked: bool,
    /// Longest wait for each Git command, in seconds.
    timeout: f64,
}

/// Start a `git diff` whose format does not depend on the user's settings.
///
/// Parameters: options - further options; revisions - what to compare.
/// Returns: Git operands.
fn operands<'a>(options: &[&'a str], revisions: &'a [String]) -> Vec<&'a str> {
    trace!("changes::operands: options={options:?} revisions={revisions:?}");
    let mut result = vec!["diff", "--no-ext-diff", "--no-color", "--unified=3"];
    result.extend(["--src-prefix=a/", "--dst-prefix=b/"]);
    result.extend(options);
    result.extend(revisions.iter().map(String::as_str));
    result.push("--");
    trace!("changes::operands: result={}", result.len());
    result
}

/// Read the changed files, sorted by name.
///
/// Parameters: request - checkout and revisions.
/// Returns: the files, or what Git reported.
pub fn files(request: &Request) -> Result<Vec<File>, String> {
    trace!("changes::files: request={request:?}");
    let root = decode_path(&request.root);
    let limit = Duration::from_secs_f64(request.timeout);
    let output = git::run(&root, &operands(&["--find-renames"], &request.revisions), limit)?;
    let mut result = patch::parse(&String::from_utf8_lossy(&output));
    if request.untracked {
        let tracked: HashSet<Vec<u8>> = result.iter().map(|file| file.path.clone()).collect();
        for name in untracked::names(&root, limit)? {
            if !tracked.contains(&name) {
                result.push(untracked::read(&root, &name)?);
            }
        }
    }
    result.sort_by(|left, right| left.path.cmp(&right.path));
    trace!("changes::files: result={}", result.len());
    Ok(result)
}

/// Write every change as one patch, including untracked files.
///
/// Parameters: request - checkout and revisions.
/// Returns: patch text, or what Git reported.
pub fn text(request: &Request) -> Result<String, String> {
    trace!("changes::text: request={request:?}");
    let root = decode_path(&request.root);
    let limit = Duration::from_secs_f64(request.timeout);
    let output = git::run(&root, &operands(&[], &request.revisions), limit)?;
    let mut result = String::from_utf8_lossy(&output).replace("\r\n", "\n");
    for name in untracked::names(&root, limit)? {
        result.push_str(&untracked::patch(&root, &name)?);
    }
    trace!("changes::text: result={}", result.len());
    Ok(result)
}
