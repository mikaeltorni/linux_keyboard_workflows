//! Finds local branches with commits to push, and where each one goes.
//!
//! Only local tracking refs are read. Nothing is fetched, changed or pushed.

use crate::delivery::pinned;
use super::{query, worktrees};
use crate::trace;
use serde::Serialize;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::path::Path;

/// Fields read for every branch, separated by tabs.
const REF_FORMAT: &str = "--format=%(refname)%09%(objectname)%09%(symref)%09%(symref:short)\
%09%(upstream)%09%(upstream:short)%09%(upstream:remotename)%09%(upstream:remoteref)%09%(HEAD)";

/// One outgoing commit.
#[derive(Serialize, Debug, PartialEq)]
pub struct Commit {
    sha: String,
    subject: String,
}

/// One local branch and its push destination.
#[derive(Serialize, Debug, PartialEq)]
pub struct Target {
    pub branch_name: String,
    pub remote_name: String,
    pub remote_ref: String,
    /// Ref the outgoing commits are compared with, when there is one.
    pub review_base: Option<String>,
    ahead: u64,
    pub behind: u64,
    set_upstream: bool,
    /// Outgoing commits, oldest first.
    commits: Vec<Commit>,
    /// Full ID of the review base, or its name when it is not a listed ref.
    #[serde(skip)]
    pub base_id: Option<String>,
}

/// One branch, local or remote-tracking.
struct Branch {
    object: String,
    symref: String,
    symref_short: String,
    upstream: String,
    upstream_short: String,
    upstream_remote: String,
    upstream_ref: String,
    /// Whether the examined checkout has this branch checked out.
    is_current: bool,
}

/// A ref to compare with: its full name for Git and its name for the user.
#[derive(Clone)]
struct Base {
    full: String,
    shown: String,
}

/// What one repository looks like before its branches are examined.
pub struct Repository<'a> {
    folder: &'a Path,
    remotes: BTreeSet<String>,
    settings: HashMap<String, String>,
    refs: HashMap<String, Branch>,
    /// Local branches already contained in a base ref, by base.
    merged: HashMap<String, HashSet<String>>,
}

/// Choose where a branch is pushed.
///
/// A configured remote that does not exist is ambiguous, so it is not replaced
/// by a lower-priority one.
///
/// Parameters: setting - reads one Git setting; branch - branch name;
/// remotes - known remotes.
/// Returns: the remote, or nothing when the choice is unclear.
pub fn choose_remote(
    setting: impl Fn(&str) -> Option<String>,
    branch: &str,
    remotes: &BTreeSet<String>,
) -> Option<String> {
    trace!("targets::choose_remote: branch={branch} remotes={remotes:?}");
    let configured = [
        format!("branch.{branch}.pushremote"),
        "remote.pushdefault".to_owned(),
        format!("branch.{branch}.remote"),
    ]
    .iter()
    .find_map(|name| setting(name).filter(|value| !value.is_empty()));
    let result = match configured {
        Some(remote) => remotes.contains(&remote).then_some(remote),
        None if remotes.len() == 1 => remotes.first().cloned(),
        None => None,
    };
    trace!("targets::choose_remote: result={result:?}");
    result
}

/// Read all Git settings of a repository.
///
/// Parameters: folder - project folder.
/// Returns: the last value of every setting; names are as Git prints them.
pub fn settings(folder: &Path) -> HashMap<String, String> {
    trace!("targets::settings: folder={}", folder.display());
    let text = query(folder, &["config", "--null", "--list"]).unwrap_or_default();
    let result: HashMap<String, String> = text
        .split('\0')
        .filter_map(|entry| entry.split_once('\n'))
        .map(|(name, value)| (name.to_owned(), value.trim().to_owned()))
        .collect();
    // Settings can hold credentials, so only their number is traced.
    trace!("targets::settings: length={}", result.len());
    result
}

/// List the remotes of a repository, as `git remote` does, without another Git process.
///
/// Parameters: settings - all Git settings.
/// Returns: remote names.
pub fn remotes(settings: &HashMap<String, String>) -> BTreeSet<String> {
    trace!("targets::remotes: length={}", settings.len());
    let result = settings
        .keys()
        .filter_map(|key| key.strip_prefix("remote.")?.rsplit_once('.'))
        .map(|(name, _)| name.to_owned())
        .collect();
    trace!("targets::remotes: result={result:?}");
    result
}

/// Choose the push remote of one branch.
///
/// Parameters: folder - project folder; branch - branch name;
/// remotes - known remotes.
/// Returns: the remote, or nothing when the choice is unclear.
pub fn push_remote(folder: &Path, branch: &str, remotes: &BTreeSet<String>) -> Option<String> {
    trace!("targets::push_remote: folder={} branch={branch}", folder.display());
    let settings = settings(folder);
    let result = choose_remote(|name| settings.get(name).cloned(), branch, remotes);
    trace!("targets::push_remote: result={result:?}");
    result
}

impl<'a> Repository<'a> {
    /// Read remotes, settings and branches.
    ///
    /// Parameters: folder - project folder.
    /// Returns: the repository, or nothing without a readable one with remotes.
    pub fn read(folder: &'a Path) -> Option<Self> {
        trace!("targets::read: folder={}", folder.display());
        let settings = settings(folder);
        let remotes = remotes(&settings);
        if remotes.is_empty() {
            trace!("targets::read: result=None");
            return None;
        }
        let text = query(folder, &["for-each-ref", REF_FORMAT, "refs/heads", "refs/remotes"])?;
        let refs = text
            .lines()
            .map(|line| {
                let mut fields = line.split('\t').map(|field| field.trim().to_owned());
                let mut next = || fields.next().unwrap_or_default();
                let name = next();
                let branch = Branch {
                    object: next(),
                    symref: next(),
                    symref_short: next(),
                    upstream: next(),
                    upstream_short: next(),
                    upstream_remote: next(),
                    upstream_ref: next(),
                    is_current: next() == "*",
                };
                (name, branch)
            })
            .collect();
        let result =
            Self { folder, remotes, settings, refs, merged: HashMap::new() };
        trace!("targets::read: refs={}", result.refs.len());
        Some(result)
    }

    /// Name the branch that is checked out here.
    ///
    /// Parameters: self - repository.
    /// Returns: the branch name and its commit, or nothing when HEAD is detached.
    pub fn current(&self) -> Option<(String, String)> {
        trace!("targets::current: folder={}", self.folder.display());
        let result = self.refs.iter().find(|(_, branch)| branch.is_current).and_then(|(full, branch)| {
            Some((full.strip_prefix("refs/heads/")?.to_owned(), branch.object.clone()))
        });
        trace!("targets::current: result={result:?}");
        result
    }

    /// Exclude what the remotes have, by commit ID so that the answer can be kept.
    ///
    /// Parameters: self - repository; tip - revision to list.
    /// Returns: the revisions for Git.
    fn unpublished(&self, tip: &str) -> Vec<String> {
        trace!("targets::unpublished: tip={tip}");
        let remote = self.refs.iter().filter(|(name, _)| name.starts_with("refs/remotes/"));
        let known: BTreeSet<&String> = remote.map(|(_, branch)| &branch.object).collect();
        let mut result = vec![tip.to_owned()];
        if !known.is_empty() {
            result.push("--not".to_owned());
            result.extend(known.into_iter().cloned());
        }
        trace!("targets::unpublished: length={}", result.len());
        result
    }

    /// Tell whether a commit is missing from every remote-tracking branch.
    ///
    /// Parameters: self - repository; tip - full commit ID.
    /// Returns: whether it is unpublished; false when Git cannot tell.
    pub fn is_unpublished(&self, tip: &str) -> bool {
        trace!("targets::is_unpublished: tip={tip}");
        let range = self.unpublished(tip);
        let mut arguments = vec!["rev-list", "--max-count=1"];
        arguments.extend(range.iter().map(String::as_str));
        let result = history(self.folder, &arguments).is_some_and(|id| !id.is_empty());
        trace!("targets::is_unpublished: result={result}");
        result
    }

    /// Tell whether a ref exists.
    ///
    /// Parameters: self - repository; name - full ref name.
    /// Returns: whether it points to a commit.
    fn exists(&self, name: &str) -> bool {
        trace!("targets::exists: self name={name}");
        let listed = name.starts_with("refs/heads/") || name.starts_with("refs/remotes/");
        let result = self.refs.contains_key(name)
            || !listed
                && query(self.folder, &["rev-parse", "--verify", &format!("{name}^{{commit}}")])
                    .is_some();
        trace!("targets::exists: result={result}");
        result
    }

    /// Find the default branch of a remote among the local tracking refs.
    ///
    /// Parameters: self - repository; remote - remote name.
    /// Returns: the ref, or nothing when none is available.
    fn remote_default(&self, remote: &str) -> Option<Base> {
        trace!("targets::remote_default: self remote={remote}");
        let head = self
            .refs
            .get(&format!("refs/remotes/{remote}/HEAD"))
            .filter(|head| !head.symref.is_empty())
            .map(|head| Base { full: head.symref.clone(), shown: head.symref_short.clone() });
        let result = head.or_else(|| {
            ["main", "master"]
                .iter()
                .map(|name| format!("refs/remotes/{remote}/{name}"))
                .find(|name| self.refs.contains_key(name))
                .map(|name| Base { full: name.clone(), shown: name })
        });
        trace!("targets::remote_default: result={:?}", result.as_ref().map(|base| &base.shown));
        result
    }

    /// Tell whether a base ref already contains a branch.
    ///
    /// One Git call answers this for all branches, so that finished branches
    /// need no call of their own.
    ///
    /// Parameters: self - repository; base - full base ref; branch - full branch ref.
    /// Returns: whether the branch has nothing new; false when Git cannot tell.
    fn is_merged(&mut self, base: &str, branch: &str) -> bool {
        trace!("targets::is_merged: self base={base} branch={branch}");
        let folder = self.folder;
        let result = self
            .merged
            .entry(base.to_owned())
            .or_insert_with(|| {
                let merged = format!("--merged={base}");
                query(folder, &["for-each-ref", &merged, "--format=%(refname)", "refs/heads"])
                    .unwrap_or_default()
                    .lines()
                    .map(str::to_owned)
                    .collect()
            })
            .contains(branch);
        trace!("targets::is_merged: result={result}");
        result
    }

    /// Work out the push destination of one branch.
    ///
    /// Parameters: self - repository; name - branch name; limit - most commits
    /// to list; alone - whether this is the only branch examined.
    /// Returns: the target, or nothing when there is nothing to push or the
    /// destination is unclear.
    pub fn target(&mut self, name: &str, limit: usize, alone: bool) -> Option<Target> {
        trace!("targets::target: self name={name} limit={limit} alone={alone}");
        let local = format!("refs/heads/{name}");
        let remote = choose_remote(|key| self.settings.get(key).cloned(), name, &self.remotes)?;
        let branch = &self.refs[&local];
        let upstream = (!branch.upstream.is_empty())
            .then(|| Base { full: branch.upstream.clone(), shown: branch.upstream_short.clone() });
        let tracking = upstream
            .clone()
            .filter(|_| branch.upstream_remote == remote && branch.upstream_ref == local)
            .unwrap_or_else(|| {
                let full = format!("refs/remotes/{remote}/{name}");
                Base { shown: full.clone(), full }
            });
        let object = branch.object.clone();
        let set_upstream = upstream.is_none();
        let pushed = self.exists(&tracking.full);
        let base = if pushed {
            Some(tracking)
        } else {
            upstream.or_else(|| self.remote_default(&remote)).or_else(|| {
                let mut others = self.remotes.iter().filter(|other| **other != remote);
                match (others.next(), others.next()) {
                    (Some(other), None) => self.remote_default(other),
                    _ => None,
                }
            })
        };
        if let Some(base) = &base {
            let same = self.refs.get(&base.full).is_some_and(|known| known.object == object);
            if same || !alone && self.is_merged(&base.full, &local) {
                trace!("targets::target: result=None");
                return None;
            }
        }
        let base_id = base
            .as_ref()
            .map(|base| self.refs.get(&base.full).map_or(base.full.clone(), |known| known.object.clone()));
        let range: Vec<String> = match &base_id {
            Some(base) => vec![format!("{base}..{object}")],
            None => self.unpublished(&object),
        };
        let (behind, ahead) = match &base_id {
            Some(base) if pushed => {
                let both = format!("{base}...{object}");
                let text = history(self.folder, &["rev-list", "--left-right", "--count", &both])?;
                let (behind, ahead) = text.split_once('\t')?;
                (behind.parse().ok()?, ahead.parse().ok()?)
            }
            _ => {
                let mut arguments = vec!["rev-list", "--count"];
                arguments.extend(range.iter().map(String::as_str));
                (0, history(self.folder, &arguments)?.parse().ok()?)
            }
        };
        if ahead == 0 {
            trace!("targets::target: result=None");
            return None;
        }
        let result = Target {
            branch_name: name.to_owned(),
            remote_name: remote,
            remote_ref: local,
            review_base: base.map(|base| base.shown),
            ahead,
            behind,
            set_upstream,
            commits: outgoing(self.folder, &range, limit),
            base_id,
        };
        trace!("targets::target: result={result:?}");
        Some(result)
    }
}

/// Read history, reusing an answer that full commit IDs decide.
///
/// Parameters: folder - checkout; arguments - Git operands.
/// Returns: Git's answer, or nothing when it failed.
pub fn history(folder: &Path, arguments: &[&str]) -> Option<String> {
    trace!("targets::history: folder={} arguments={arguments:?}", folder.display());
    let result = pinned::answer(&folder.to_string_lossy(), arguments, || query(folder, arguments));
    trace!("targets::history: result={:?}", result.as_ref().map(String::len));
    result
}

/// List the newest outgoing commits.
///
/// Parameters: folder - project folder; range - revisions to list;
/// limit - most commits to list.
/// Returns: the commits, oldest first.
fn outgoing(folder: &Path, range: &[String], limit: usize) -> Vec<Commit> {
    trace!("targets::outgoing: folder={} range={range:?} limit={limit}", folder.display());
    let count = format!("--max-count={}", limit.max(1));
    let mut arguments = vec!["log", &count, "--format=%h%x09%s"];
    arguments.extend(range.iter().map(String::as_str));
    let mut result: Vec<Commit> = history(folder, &arguments)
        .unwrap_or_default()
        .lines()
        .filter(|line| !line.is_empty())
        .map(|line| {
            let (sha, subject) = line.split_once('\t').unwrap_or((line, ""));
            Commit { sha: sha.trim().to_owned(), subject: subject.trim().to_owned() }
        })
        .collect();
    result.reverse();
    trace!("targets::outgoing: length={}", result.len());
    result
}

/// List the branches of a project that have commits to push.
///
/// Branches checked out in other worktrees are left out, unless one branch is
/// asked for by name.
///
/// Parameters: folder - project folder; limit - most commits to list per
/// branch; session_branch - the only branch to examine, when given.
/// Returns: the targets by branch name; empty when Git cannot report the state.
pub fn list(folder: &Path, limit: usize, session_branch: Option<&str>) -> Vec<Target> {
    trace!(
        "targets::list: folder={} limit={limit} session_branch={session_branch:?}",
        folder.display()
    );
    let state = Repository::read(folder).zip(worktrees::linked_branches(folder));
    let Some((mut repository, linked)) = state else {
        trace!("targets::list: result=[]");
        return Vec::new();
    };
    let mut names: Vec<String> = repository
        .refs
        .keys()
        .filter_map(|name| name.strip_prefix("refs/heads/"))
        .filter(|name| session_branch.map_or(!linked.contains(*name), |only| *name == only))
        .map(str::to_owned)
        .collect();
    names.sort_by_key(|name| (name.to_lowercase(), name.clone()));
    let result: Vec<Target> = names
        .iter()
        .filter_map(|name| repository.target(name, limit, session_branch.is_some()))
        .collect();
    trace!("targets::list: length={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Read each push destination from tracking refs and settings.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn finds_outgoing_branches() {
        trace!("finds_outgoing_branches: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        assert_eq!(list(&folder, 5, None), []);
        git(root.path(), &["init", "-q", "--bare", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        git(&folder, &["push", "-q", "-u", "origin", "master"]);
        git(&folder, &["branch", "merged"]);
        git(&folder, &["switch", "-qc", "Side"]);
        git(&folder, &["commit", "-q", "--allow-empty", "-m", "First"]);
        git(&folder, &["commit", "-q", "--allow-empty", "-m", "Second"]);
        // A tag of the same name must not hide the branch.
        git(&folder, &["tag", "Side"]);
        git(&folder, &["worktree", "add", "-q", "-b", "task", "../linked"]);

        let found = list(&folder, 1, None);
        assert_eq!(found.len(), 1, "{found:?}");
        let side = &found[0];
        assert_eq!((side.branch_name.as_str(), side.remote_name.as_str()), ("Side", "origin"));
        assert_eq!(side.remote_ref, "refs/heads/Side");
        assert_eq!(side.review_base.as_deref(), Some("refs/remotes/origin/master"));
        assert_eq!((side.ahead, side.behind, side.set_upstream), (2, 0, true));
        assert_eq!(side.commits.len(), 1);
        assert_eq!(side.commits[0].subject, "Second");

        let task = list(&folder, 5, Some("task"));
        assert_eq!(task.len(), 1);
        let subjects: Vec<_> = task[0].commits.iter().map(|commit| &commit.subject).collect();
        assert_eq!(subjects, ["First", "Second"]);
        assert_eq!(list(&folder, 5, Some("merged")), []);
        trace!("finds_outgoing_branches: result=()");
    }

    /// Find remote names in settings, including names with dots.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn lists_remotes() {
        trace!("lists_remotes: parameters=none");
        let keys = ["remote.origin.url", "remote.origin.fetch", "remote.a.b.url", "remote.pushdefault", "user.name"];
        let settings = keys.map(|key| (key.to_owned(), String::new())).into();
        assert_eq!(remotes(&settings), BTreeSet::from(["a.b".to_owned(), "origin".to_owned()]));
        trace!("lists_remotes: result=()");
    }

    /// Follow the configured remote, and refuse an unclear one.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn chooses_a_clear_remote() {
        trace!("chooses_a_clear_remote: parameters=none");
        let one = BTreeSet::from(["origin".to_owned()]);
        let two = BTreeSet::from(["backup".to_owned(), "origin".to_owned()]);
        let choose = |entries: &[(&str, &str)], remotes: &BTreeSet<String>| {
            let read = |name: &str| {
                entries.iter().find(|(key, _)| *key == name).map(|(_, value)| (*value).to_owned())
            };
            choose_remote(read, "a", remotes)
        };
        assert_eq!(choose(&[], &one).as_deref(), Some("origin"));
        assert_eq!(choose(&[], &two), None);
        let settings = [("remote.pushdefault", "backup"), ("branch.a.remote", "origin")];
        assert_eq!(choose(&settings, &two).as_deref(), Some("backup"));
        let stale = [("branch.a.pushremote", "gone"), ("branch.a.remote", "origin")];
        assert_eq!(choose(&stale, &two), None);
        assert_eq!(choose(&[("branch.a.remote", ".")], &one), None);
        trace!("chooses_a_clear_remote: result=()");
    }
}
