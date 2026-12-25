//! Lines changed but not committed in a project and its linked worktrees.

use super::{checkout, query};
use crate::trace;
use serde::Serialize;
use std::cmp::Reverse;
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{LazyLock, Mutex};
use std::time::{Duration, Instant};

/// Most linked worktrees to read for one project. A larger project is marked partial.
const MOST_WORKTREES: usize = 256;
/// Worktrees read at the same time.
const READERS: usize = 4;
/// How long the counts of linked worktrees are reused. The project's own checkout is
/// read every time, because that is where the user types.
const SWEEP_AGE: Duration = Duration::from_secs(45);
/// The last full read of each project.
static SWEEPS: LazyLock<Mutex<HashMap<PathBuf, (Instant, Summary)>>> = LazyLock::new(Mutex::default);

/// Uncommitted lines of one checkout. Untracked and binary files are not counted.
#[derive(Serialize, Debug, Clone, PartialEq)]
pub struct Entry {
    pub path: String,
    /// Folder name.
    pub label: String,
    /// Branch name, or nothing when detached or not read yet.
    pub branch: Option<String>,
    pub is_main: bool,
    pub added: u64,
    pub removed: u64,
}

/// Uncommitted lines of a whole project.
#[derive(Serialize, Debug, Clone, PartialEq)]
pub struct Summary {
    /// One entry per checkout, the most changed one first.
    pub entries: Vec<Entry>,
    /// Whether some worktrees are missing from the counts.
    pub partial: bool,
}

/// Count the uncommitted lines of a project.
///
/// Parameters: path - project path; quick - skip the linked worktrees.
/// Returns: the counts, or nothing when the path is not a checkout.
pub fn summary(path: &str, quick: bool) -> Option<Summary> {
    trace!("changes::summary: path={path} quick={quick}");
    let main = checkout(path)?;
    let result = if quick {
        Summary { entries: vec![entry(&main, None, true)], partial: true }
    } else {
        refresh(&main, SWEEP_AGE)
    };
    trace!("changes::summary: entries={}", result.entries.len());
    Some(result)
}

/// Count every checkout, reusing recent counts of the linked worktrees.
///
/// Parameters: main - the project's checkout; age - how old reused counts may be.
/// Returns: the counts.
fn refresh(main: &Path, age: Duration) -> Summary {
    trace!("changes::refresh: main={} age={age:?}", main.display());
    let known = {
        let sweeps = SWEEPS.lock().unwrap_or_else(|error| error.into_inner());
        sweeps.get(main).filter(|(swept, _)| swept.elapsed() < age).map(|(_, known)| known.clone())
    };
    let result = if let Some(mut known) = known {
        for item in known.entries.iter_mut().filter(|item| item.is_main) {
            *item = entry(main, item.branch.take(), true);
        }
        sort(&mut known.entries);
        known
    } else {
        let started = Instant::now();
        let fresh = sweep(main, MOST_WORKTREES);
        let mut sweeps = SWEEPS.lock().unwrap_or_else(|error| error.into_inner());
        sweeps.insert(main.to_owned(), (started, fresh.clone()));
        fresh
    };
    trace!("changes::refresh: entries={}", result.entries.len());
    result
}

/// Read the project's checkout and its linked worktrees, several at a time.
///
/// Parameters: main - the project's checkout; most - most linked worktrees to read.
/// Returns: the counts; removed worktrees are left out.
fn sweep(main: &Path, most: usize) -> Summary {
    trace!("changes::sweep: main={} most={most}", main.display());
    let listing = query(main, &["worktree", "list", "--porcelain"]).unwrap_or_default();
    let mut branch = None;
    let mut linked = Vec::new();
    for (path, name) in worktrees(&listing) {
        match checkout(path) {
            Some(folder) if folder == main => branch = name,
            folder => linked.push((folder, name)),
        }
    }
    let partial = linked.len() > most;
    linked.truncate(most);
    let next = AtomicUsize::new(0);
    let read = || {
        let mut found = Vec::new();
        while let Some((folder, name)) = linked.get(next.fetch_add(1, Ordering::Relaxed)) {
            found.extend(folder.as_ref().map(|folder| entry(folder, name.clone(), false)));
        }
        found
    };
    let mut entries = std::thread::scope(|scope| {
        let readers: Vec<_> = (0..READERS.min(linked.len())).map(|_| scope.spawn(read)).collect();
        let mut entries = vec![entry(main, branch, true)];
        entries.extend(readers.into_iter().flat_map(|reader| reader.join().unwrap_or_default()));
        entries
    });
    sort(&mut entries);
    trace!("changes::sweep: entries={} partial={partial}", entries.len());
    Summary { entries, partial }
}

/// Order checkouts: most changed lines first, then the main one, then by name.
///
/// Parameters: entries - checkouts to order in place.
/// Returns: nothing.
fn sort(entries: &mut [Entry]) {
    trace!("changes::sort: entries={}", entries.len());
    entries.sort_by(|left, right| {
        let key = |item: &Entry| (Reverse(item.added + item.removed), !item.is_main);
        key(left).cmp(&key(right)).then_with(|| left.label.cmp(&right.label))
    });
    trace!("changes::sort: result=()");
}

/// Read the paths and branches of `git worktree list --porcelain`.
///
/// Parameters: listing - Git's answer.
/// Returns: each worktree's path, with its branch unless detached.
fn worktrees(listing: &str) -> Vec<(&str, Option<String>)> {
    trace!("changes::worktrees: length={}", listing.len());
    let mut result: Vec<(&str, Option<String>)> = Vec::new();
    for line in listing.lines() {
        if let Some(path) = line.strip_prefix("worktree ") {
            result.push((path, None));
        } else if let (Some(name), Some(last)) = (line.strip_prefix("branch refs/heads/"), result.last_mut()) {
            last.1 = Some(name.to_owned());
        }
    }
    trace!("changes::worktrees: result={}", result.len());
    result
}

/// Count the uncommitted lines of one checkout.
///
/// Parameters: folder - checkout; branch - its branch; main - whether it is the project's own.
/// Returns: the entry, with zeros when Git cannot compare.
fn entry(folder: &Path, branch: Option<String>, main: bool) -> Entry {
    trace!("changes::entry: folder={} main={main}", folder.display());
    // Without a first commit there is no HEAD, so edits are compared with the staged files.
    let output = query(folder, &["diff", "--numstat", "HEAD"])
        .or_else(|| query(folder, &["diff", "--numstat"]))
        .unwrap_or_default();
    let (added, removed) = count(&output);
    trace!("changes::entry: added={added} removed={removed}");
    Entry {
        path: folder.to_string_lossy().into_owned(),
        label: folder.file_name().unwrap_or_default().to_string_lossy().into_owned(),
        branch,
        is_main: main,
        added,
        removed,
    }
}

/// Add up the counts of `git diff --numstat`. Binary files show `-` and count as nothing.
///
/// Parameters: output - Git's answer.
/// Returns: added and removed lines.
fn count(output: &str) -> (u64, u64) {
    trace!("changes::count: length={}", output.len());
    let result = output.lines().fold((0, 0), |(added, removed), line| {
        let mut parts = line.split('\t').map(|part| part.parse::<u64>().unwrap_or(0));
        (added + parts.next().unwrap_or(0), removed + parts.next().unwrap_or(0))
    });
    trace!("changes::count: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// List the parts of a summary that tests compare.
    ///
    /// Parameters: summary - counted project.
    /// Returns: label, branch, main flag, added and removed lines of each checkout.
    fn rows(summary: &Summary) -> Vec<(&str, Option<&str>, bool, u64, u64)> {
        trace!("rows: entries={}", summary.entries.len());
        let result = summary
            .entries
            .iter()
            .map(|item| (item.label.as_str(), item.branch.as_deref(), item.is_main, item.added, item.removed))
            .collect();
        trace!("rows: result={result:?}");
        result
    }

    /// Count the main checkout and linked worktrees, and leave out a deleted one.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn counts_every_checkout() {
        trace!("counts_every_checkout: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        git(&folder, &["worktree", "add", "-q", "-b", "feat/a", "../a"]);
        git(&folder, &["worktree", "add", "-q", "--detach", "../b"]);
        git(&folder, &["worktree", "add", "-q", "-b", "gone", "../gone"]);
        std::fs::remove_dir_all(root.path().join("gone")).unwrap();
        std::fs::write(folder.join("file.txt"), "one\n").unwrap();
        std::fs::write(root.path().join("a/file.txt"), "1\n2\n3\n").unwrap();
        std::fs::write(root.path().join("b/new.txt"), "untracked\n").unwrap();
        let path = folder.to_str().unwrap();
        let quick = summary(path, true).unwrap();
        assert_eq!((rows(&quick), quick.partial), (vec![("app", None, true, 0, 1)], true));
        let full = summary(path, false).unwrap();
        let expected = [("a", Some("feat/a"), false, 3, 2), ("app", Some("master"), true, 0, 1), ("b", None, false, 0, 0)];
        assert_eq!((rows(&full).as_slice(), full.partial), (expected.as_slice(), false));
        let main = checkout(path).unwrap();
        assert!(sweep(&main, 1).partial);
        trace!("counts_every_checkout: result=()");
    }

    /// Read the main checkout again while the counts of its worktrees are reused.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reuses_recent_worktree_counts() {
        trace!("reuses_recent_worktree_counts: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        git(&folder, &["worktree", "add", "-q", "-b", "a", "../a"]);
        let main = checkout(folder.to_str().unwrap()).unwrap();
        let hour = Duration::from_secs(3600);
        assert_eq!(refresh(&main, hour).entries.len(), 2);
        std::fs::write(folder.join("file.txt"), "one\ntwo\nthree\n").unwrap();
        std::fs::write(root.path().join("a/file.txt"), "").unwrap();
        let expected = [("app", Some("master"), true, 1, 0), ("a", Some("a"), false, 0, 0)];
        assert_eq!(rows(&refresh(&main, hour)), expected);
        let expected = [("a", Some("a"), false, 0, 2), ("app", Some("master"), true, 1, 0)];
        assert_eq!(rows(&refresh(&main, Duration::ZERO)), expected);
        trace!("reuses_recent_worktree_counts: result=()");
    }

    /// Skip binary files, and compare staged files before the first commit.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn copes_with_unusual_checkouts() {
        trace!("copes_with_unusual_checkouts: parameters=none");
        assert_eq!(count("3\t1\ta.txt\n-\t-\timage.png\nodd line\n2\t0\tb.txt"), (5, 1));
        assert_eq!(summary("", false), None);
        assert_eq!(summary("/missing", true), None);
        let root = tempfile::tempdir().unwrap();
        git(root.path(), &["init", "-q"]);
        std::fs::write(root.path().join("file.txt"), "one\n").unwrap();
        git(root.path(), &["add", "."]);
        std::fs::write(root.path().join("file.txt"), "one\ntwo\n").unwrap();
        let summary = summary(root.path().to_str().unwrap(), true).unwrap();
        assert_eq!((summary.entries[0].added, summary.entries[0].removed), (1, 0));
        trace!("copes_with_unusual_checkouts: result=()");
    }
}
