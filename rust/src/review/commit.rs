//! Commits a reviewed checkout, and only what the review showed.
use super::{decode_path, git, join, snapshot, untracked};
use crate::trace;
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::ffi::{OsStr, OsString};
use std::path::Path;
use std::sync::LazyLock;
use std::time::Duration;

/// Hooks may run tests, so a commit may take longer than other commands.
pub const COMMIT_LIMIT: Duration = Duration::from_secs(120);

static SUBJECT: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"^(?:feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)",
        r"(?:\([a-zA-Z0-9._/-]+\))?!?: [^\p{Cc}]{1,100}$"
    ))
    .expect("the pattern is valid")
});

/// What to commit.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    root: String,
    subject: String,
    /// Hash of the reviewed changes, when known.
    expected: Option<String>,
    /// Longest wait for each Git command except the commit, in seconds.
    timeout: f64,
}

/// The new commit, or none when the files changed after the review.
#[derive(Debug, Serialize)]
pub struct Outcome {
    commit: Option<String>,
}

/// Check that a subject is one conventional line.
///
/// Parameters: subject - generated or typed text.
/// Returns: the subject without outer spaces, or why it is refused.
fn clean(subject: &str) -> Result<&str, String> {
    trace!("commit::clean: subject={subject:?}");
    let result = subject.trim();
    let single = result.split_whitespace().collect::<Vec<_>>().join(" ") == result;
    if !single || !SUBJECT.is_match(result) {
        return Err("Qwen returned an invalid conventional commit subject".into());
    }
    trace!("commit::clean: result={result}");
    Ok(result)
}

/// Refuse files that still contain the marks of a merge conflict. Staging them would hide it.
///
/// Parameters: root - checkout; limit - longest wait for Git.
/// Returns: unit, or the unresolved file.
fn refuse_conflicts(root: &Path, limit: Duration) -> Result<(), String> {
    trace!("commit::refuse_conflicts: root={}", root.display());
    let unmerged = ["diff", "--name-only", "--no-renames", "--diff-filter=U", "-z"];
    for name in git::names(&git::run(root, &unmerged, limit)?) {
        let path = join(root, &name);
        let marked = std::fs::read(&path)
            .is_ok_and(|text| text.split(|byte| *byte == b'\n').any(|line| line.starts_with(b"<<<<<<< ")));
        if marked {
            return Err(format!("{} still has a merge conflict", String::from_utf8_lossy(&name)));
        }
    }
    trace!("commit::refuse_conflicts: result=()");
    Ok(())
}

/// Stage tracked changes and reviewed untracked files in a linked worktree.
///
/// Git fails when `git add` receives an exclude pathspec naming a gitignored `tmp/` directory,
/// so linked checkouts stage tracked updates first and add only the exact non-ignored paths from
/// `untracked::names`.
///
/// Parameters: root - linked checkout; limit - longest wait for Git.
/// Returns: unit, or what Git reported.
fn stage_linked(root: &Path, limit: Duration) -> Result<(), String> {
    trace!("commit::stage_linked: root={} limit={limit:?}", root.display());
    git::run(root, &["add", "--update", "--", ":/"], limit)?;
    let additions = untracked::names(root, limit)?;
    if !additions.is_empty() {
        let folder = tempfile::tempdir().map_err(|error| error.to_string())?;
        let path_file = folder.path().join("paths");
        let mut bytes = Vec::new();
        for name in &additions {
            bytes.extend_from_slice(name);
            bytes.push(0);
        }
        std::fs::write(&path_file, &bytes).map_err(|error| error.to_string())?;
        let mut from_file = OsString::from("--pathspec-from-file=");
        from_file.push(&path_file);
        git::run(
            root,
            &[
                OsStr::new("--literal-pathspecs"),
                OsStr::new("add"),
                OsStr::new("--pathspec-file-nul"),
                from_file.as_os_str(),
            ],
            limit,
        )?;
    }
    trace!("commit::stage_linked: result=()");
    Ok(())
}

/// Stage every reviewed change and commit it.
///
/// Parameters: request - checkout, subject and reviewed state.
/// Returns: the outcome, or what failed.
pub fn all(request: &Request) -> Result<Outcome, String> {
    trace!("commit::all: request={request:?}");
    let subject = clean(&request.subject)?;
    let limit = Duration::from_secs_f64(request.timeout);
    let root = decode_path(&request.root);
    let is_reviewed = || -> Result<bool, String> {
        Ok(match &request.expected {
            Some(expected) => snapshot::of(&root, limit)? == *expected,
            None => true,
        })
    };
    let changed = Outcome { commit: None };
    if !is_reviewed()? {
        trace!("commit::all: result={changed:?}");
        return Ok(changed);
    }
    refuse_conflicts(&root, limit)?;
    if root.join(".git").is_file() {
        stage_linked(&root, limit)?;
    } else {
        git::run(&root, &["add", "--all", "--", ":/"], limit)?;
    }
    // An edit during staging may already be in the index.
    if !is_reviewed()? {
        trace!("commit::all: result={changed:?}");
        return Ok(changed);
    }
    if git::run(&root, &["diff", "--cached", "--name-only", "--no-renames", "-z"], limit)?.is_empty() {
        return Err("selected worktree has no changes to commit".into());
    }
    git::run(&root, &["commit", "-m", subject], COMMIT_LIMIT)?;
    let result = Outcome { commit: Some(git::word(&root, &["rev-parse", "HEAD"], limit)?) };
    trace!("commit::all: result={result:?}");
    Ok(result)
}
