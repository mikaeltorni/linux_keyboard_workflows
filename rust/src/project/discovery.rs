//! Finds Git checkouts below a folder and the worktrees that belong to them.

use crate::notes::paths::expand_user;
use crate::review::git;
use crate::trace;
use std::collections::HashMap;
use std::path::{Component, Path, PathBuf};
use std::time::Duration;

/// How many folders deep a checkout may lie.
const DEEPEST: usize = 4;
/// Longest wait for one Git command, because the caller handles key presses.
const GIT_LIMIT: Duration = Duration::from_secs(5);

/// Remove `.` and `..` from a path without following links.
///
/// Parameters: path - absolute or relative path, which may start with `~`.
/// Returns: the absolute path.
fn tidy(path: &Path) -> PathBuf {
    trace!("discovery::tidy: path={}", path.display());
    let path = expand_user(path);
    let full = std::path::absolute(&path).unwrap_or(path);
    let mut result = PathBuf::new();
    for part in full.components() {
        match part {
            Component::ParentDir => {
                result.pop();
            }
            Component::CurDir => {}
            other => result.push(other),
        }
    }
    trace!("discovery::tidy: result={}", result.display());
    result
}

/// List the checkouts below a folder, skipping hidden folders and nested checkouts.
///
/// Parameters: root - folder to search.
/// Returns: paths relative to the folder, in order.
pub fn checkouts(root: &Path) -> Vec<String> {
    trace!("discovery::checkouts: root={}", root.display());
    let root = tidy(root);
    let mut found = Vec::new();
    let mut pending = vec![(root.clone(), 0)];
    while let Some((folder, depth)) = pending.pop() {
        if folder.join(".git").exists() {
            let name = folder.strip_prefix(&root).ok().and_then(Path::to_str);
            found.extend(name.filter(|name| !name.is_empty()).map(str::to_owned));
            continue;
        }
        if depth >= DEEPEST {
            continue;
        }
        let Ok(entries) = std::fs::read_dir(&folder) else { continue };
        for entry in entries.flatten() {
            let hidden = entry.file_name().as_encoded_bytes().starts_with(b".");
            // Links are not followed, so a loop of links cannot trap the search.
            if !hidden && entry.file_type().is_ok_and(|kind| kind.is_dir()) {
                pending.push((entry.path(), depth + 1));
            }
        }
    }
    found.sort();
    trace!("discovery::checkouts: result={}", found.len());
    found
}

/// Run Git in a checkout and read its lines.
///
/// Parameters: folder - checkout; arguments - Git operands.
/// Returns: the lines, or none when Git fails.
fn lines(folder: &Path, arguments: &[&str]) -> Vec<String> {
    trace!("discovery::lines: folder={} arguments={}", folder.display(), arguments.len());
    let output = git::run(folder, arguments, GIT_LIMIT).unwrap_or_default();
    let result: Vec<String> = String::from_utf8_lossy(&output).lines().map(str::to_owned).collect();
    trace!("discovery::lines: result={}", result.len());
    result
}

/// List a repository's worktrees, the most recently committed first.
///
/// Parameters: folder - any checkout of the repository.
/// Returns: path, branch (empty when detached) and commit time (zero when unknown) of each.
pub fn worktrees(folder: &Path) -> Vec<(String, String, i64)> {
    trace!("discovery::worktrees: folder={}", folder.display());
    let mut rows: Vec<(String, String, String)> = Vec::new();
    for line in lines(folder, &["worktree", "list", "--porcelain"]) {
        if let Some(path) = line.strip_prefix("worktree ") {
            rows.push((path.to_owned(), String::new(), String::new()));
        } else if let Some(row) = rows.last_mut() {
            if let Some(commit) = line.strip_prefix("HEAD ") {
                row.2 = commit.to_owned();
            } else if let Some(branch) = line.strip_prefix("branch ") {
                row.1 = branch.strip_prefix("refs/heads/").unwrap_or(branch).to_owned();
            }
        }
    }
    // A new branch without commits has an all-zero HEAD, which Git cannot show.
    let commits: Vec<&str> =
        rows.iter().map(|row| row.2.as_str()).filter(|commit| commit.bytes().any(|digit| digit != b'0')).collect();
    let mut times = HashMap::new();
    if !commits.is_empty() {
        let mut arguments = vec!["log", "--no-walk", "--ignore-missing", "--format=%H %ct"];
        arguments.extend(commits);
        for line in lines(folder, &arguments) {
            if let Some((commit, time)) = line.split_once(' ') {
                times.insert(commit.to_owned(), time.parse().unwrap_or(0));
            }
        }
    }
    let mut result: Vec<(String, String, i64)> = rows
        .into_iter()
        .map(|(path, branch, commit)| {
            let present = Path::new(&path).is_dir();
            let time = times.get(&commit).copied().filter(|_| present).unwrap_or(0);
            (path, branch, time)
        })
        .collect();
    result.sort_by_key(|row| std::cmp::Reverse(row.2));
    trace!("discovery::worktrees: result={}", result.len());
    result
}

/// Read the first line of a small Git file.
///
/// Parameters: path - file.
/// Returns: the trimmed line, or nothing when it is missing or empty.
fn first_line(path: &Path) -> Option<String> {
    trace!("discovery::first_line: path={}", path.display());
    let text = std::fs::read_to_string(path).ok();
    let result = text.and_then(|text| text.lines().next().map(|line| line.trim().to_owned()));
    let result = result.filter(|line| !line.is_empty());
    trace!("discovery::first_line: result={result:?}");
    result
}

/// Find the primary checkout of a repository by reading its files, without running Git.
///
/// Parameters: checkout - primary checkout or linked worktree.
/// Returns: the primary checkout, or nothing when it cannot be told.
pub fn primary(checkout: &Path) -> Option<PathBuf> {
    trace!("discovery::primary: checkout={}", checkout.display());
    let root = tidy(checkout);
    let marker = root.join(".git");
    let result = if marker.is_dir() {
        Some(root)
    } else {
        first_line(&marker).and_then(|line| {
            let own = tidy(&root.join(line.strip_prefix("gitdir: ")?.trim()));
            let common = first_line(&own.join("commondir")).map_or(own.clone(), |common| tidy(&own.join(common)));
            (common.file_name()? == ".git").then(|| common.parent().map(Path::to_path_buf))?
        })
    };
    trace!("discovery::primary: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Checkouts are listed in order, without hidden, nested or too deep ones.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn lists_checkouts() {
        trace!("lists_checkouts: parameters=none");
        let root = tempfile::tempdir().unwrap();
        for path in ["web", "web/vendor", "api/svc", ".hidden/repo", "a/b/c/d", "a/b/c/e/f"] {
            std::fs::create_dir_all(root.path().join(path).join(".git")).unwrap();
        }
        std::os::unix::fs::symlink(root.path().join("web"), root.path().join("link")).unwrap();
        assert_eq!(checkouts(root.path()), ["a/b/c/d", "api/svc", "web"]);
        assert!(checkouts(&root.path().join("web")).is_empty());
        assert!(checkouts(&root.path().join("missing")).is_empty());
        trace!("lists_checkouts: result=()");
    }

    /// Worktrees carry their branch and time, and lead back to the primary checkout.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn lists_worktrees() {
        trace!("lists_worktrees: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().canonicalize().unwrap().join("app");
        repository(&folder);
        git(&folder, &["worktree", "add", "-q", "-b", "task/a", "../linked"]);
        git(&folder, &["worktree", "add", "-q", "--detach", "../loose"]);
        git(&folder, &["worktree", "add", "-q", "-b", "gone", "../gone"]);
        let linked = folder.with_file_name("linked");
        std::fs::remove_dir_all(folder.with_file_name("gone")).unwrap();
        let rows = worktrees(&linked);
        let branches: Vec<&str> = rows.iter().map(|row| row.1.as_str()).collect();
        assert_eq!(branches, ["master", "task/a", "", "gone"]);
        assert!(rows[..3].iter().all(|row| row.2 > 0));
        assert_eq!(rows[3].2, 0);
        assert_eq!(primary(&linked), Some(folder.clone()));
        assert_eq!(primary(&folder), Some(folder));
        assert_eq!(primary(root.path()), None);
        assert!(worktrees(root.path()).is_empty());
        trace!("lists_worktrees: result=()");
    }
}
