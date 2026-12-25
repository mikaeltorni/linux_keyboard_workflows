//! Recent commits of a checkout and the age of the newest one.

use super::{checkout, query};
use crate::trace;
use serde::Serialize;
use std::collections::HashSet;

/// One commit on the checked-out branch.
#[derive(Serialize, Debug, PartialEq)]
pub struct Commit {
    pub sha: String,
    pub subject: String,
    /// Commit time in seconds since 1970.
    pub timestamp: i64,
    /// Whether the remote branch already has it.
    pub pushed: bool,
}

/// The newest commits of a branch.
#[derive(Serialize, Debug, PartialEq)]
pub struct Log {
    /// Branch name, or `HEAD` when detached.
    pub branch: String,
    /// Remote branch it follows, when it has one.
    pub upstream: Option<String>,
    pub commits: Vec<Commit>,
}

/// List the newest commits of a project.
///
/// Parameters: path - project path; limit - most commits to list.
/// Returns: the commits, newest first, or nothing without a readable branch.
pub fn recent(path: &str, limit: usize) -> Option<Log> {
    trace!("commits::recent: path={path} limit={limit}");
    let folder = checkout(path)?;
    let count = format!("--max-count={}", limit.max(1));
    let branch = query(&folder, &["rev-parse", "--abbrev-ref", "HEAD"]).filter(|name| !name.is_empty())?;
    let upstream = query(&folder, &["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"])
        .filter(|name| !name.is_empty());
    let rows = query(&folder, &["log", &count, "--format=%h%x09%ct%x09%s", "HEAD"]).unwrap_or_default();
    // Without a remote branch nothing is known to be pushed. The same goes for a failed comparison.
    let waiting = upstream
        .as_ref()
        .and_then(|_| query(&folder, &["log", &count, "--format=%h", "@{upstream}..HEAD"]));
    let waiting: Option<HashSet<&str>> = waiting.as_ref().map(|text| text.lines().collect());
    let commits = rows.lines().filter_map(|row| parse(row, waiting.as_ref())).collect();
    let result = Log { branch, upstream, commits };
    trace!("commits::recent: commits={}", result.commits.len());
    Some(result)
}

/// Read one row of the log.
///
/// Parameters: row - tab-separated id, time and subject; waiting - ids the remote lacks, when known.
/// Returns: the commit, or nothing for a malformed row.
fn parse(row: &str, waiting: Option<&HashSet<&str>>) -> Option<Commit> {
    trace!("commits::parse: length={}", row.len());
    let mut parts = row.splitn(3, '\t');
    let sha = parts.next().filter(|sha| !sha.is_empty())?;
    let timestamp = parts.next()?.parse().ok()?;
    let result = Commit {
        sha: sha.to_owned(),
        subject: parts.next().unwrap_or_default().trim().to_owned(),
        timestamp,
        pushed: waiting.is_some_and(|waiting| !waiting.contains(sha)),
    };
    trace!("commits::parse: pushed={}", result.pushed);
    Some(result)
}

/// Read when the newest commit was made.
///
/// Parameters: path - project path.
/// Returns: seconds since 1970, or nothing without a commit.
pub fn newest(path: &str) -> Option<i64> {
    trace!("commits::newest: path={path}");
    let result = query(&checkout(path)?, &["log", "-1", "--format=%ct", "HEAD"])?.parse().ok();
    trace!("commits::newest: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Tell pushed commits from local ones, and stay cautious without a remote branch.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn marks_pushed_commits() {
        trace!("marks_pushed_commits: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        let path = folder.to_str().unwrap();
        repository(&folder);
        let log = recent(path, 5).unwrap();
        assert_eq!((log.branch.as_str(), log.upstream, log.commits[0].pushed), ("master", None, false));
        git(root.path(), &["init", "-q", "--bare", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        git(&folder, &["push", "-q", "-u", "origin", "master"]);
        git(&folder, &["commit", "-q", "--allow-empty", "-m", "Second\tcommit"]);
        let log = recent(path, 5).unwrap();
        let rows: Vec<_> = log.commits.iter().map(|commit| (commit.subject.as_str(), commit.pushed)).collect();
        assert_eq!(rows, [("Second\tcommit", false), ("First commit", true)]);
        assert_eq!(log.upstream.as_deref(), Some("origin/master"));
        assert_eq!(recent(path, 1).unwrap().commits.len(), 1);
        assert_eq!(newest(path), Some(1_893_456_000));
        trace!("marks_pushed_commits: result=()");
    }

    /// Report nothing for paths without a commit to read.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn unusable_paths_have_no_commits() {
        trace!("unusable_paths_have_no_commits: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let empty = root.path().join("empty");
        std::fs::create_dir(&empty).unwrap();
        for path in ["", "  ", "/missing/checkout", root.path().to_str().unwrap()] {
            assert_eq!((newest(path), recent(path, 5)), (None, None), "{path}");
        }
        git(&empty, &["init", "-q"]);
        let path = empty.to_str().unwrap();
        assert_eq!((newest(path), recent(path, 5)), (None, None));
        trace!("unusable_paths_have_no_commits: result=()");
    }
}
