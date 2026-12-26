//! Reviews and pushes the branch of one session, without a required default branch.
use super::fingerprint;
use super::publish::{Outcome, PUSH_LIMIT, REJECTED};
use crate::command;
use crate::project::targets::{self, Repository};
use crate::project::query;
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::path::{Path, PathBuf};

/// Most commits listed in a review.
const LISTED: usize = 40;
/// Longest error shown to the user, in characters.
const SHOWN: usize = 300;

/// A branch to review, pinned to exact commits.
#[derive(Serialize, Debug)]
pub struct Review {
    path: PathBuf,
    base: String,
    head: String,
    fingerprint: String,
    target: targets::Target,
}

/// The commits and destination that the user approved.
#[derive(Deserialize, Clone, Debug)]
pub struct Approved {
    repo_path: PathBuf,
    branch_name: String,
    push_remote: String,
    push_ref: String,
    review_remote_fingerprint: String,
    review_base: String,
    review_head: String,
    behind: u64,
}

/// Read the commit that a name points at.
///
/// Parameters: folder - checkout; name - revision.
/// Returns: the full commit ID, or nothing when it does not exist.
fn commit(folder: &Path, name: &str) -> Option<String> {
    trace!("session::commit: name={name}");
    let result =
        query(folder, &["rev-parse", "--verify", &format!("{name}^{{commit}}")]).filter(|id| !id.is_empty());
    trace!("session::commit: result={result:?}");
    result
}

/// Tell whether one commit is contained in another.
///
/// Parameters: folder - checkout; older, newer - commits.
/// Returns: whether it is; false when Git cannot tell.
fn contains(folder: &Path, older: &str, newer: &str) -> bool {
    trace!("session::contains: older={older} newer={newer}");
    let result = query(folder, &["merge-base", "--is-ancestor", older, newer]).is_some();
    trace!("session::contains: result={result}");
    result
}

/// Read where a task branch was created.
///
/// Parameters: folder - checkout; branch - branch name.
/// Returns: the commit, or nothing when the branch history does not record it.
fn start(folder: &Path, branch: &str) -> Option<String> {
    trace!("session::start: branch={branch}");
    let history = query(folder, &["reflog", "show", "--format=%H%x09%gs", &format!("refs/heads/{branch}")])?;
    let result = history
        .lines()
        .last()
        .and_then(|line| line.split_once('\t'))
        .filter(|(_, action)| action.starts_with("branch: Created from "))
        .map(|(id, _)| id.to_owned());
    trace!("session::start: result={result:?}");
    result
}

/// Tell whether every outgoing commit was made on the task branch itself.
///
/// Parameters: folder - checkout; branch - branch name; base, head - reviewed range.
/// Returns: whether nothing unrelated would be pushed; false when Git cannot tell.
fn owns_range(folder: &Path, branch: &str, base: &str, head: &str) -> bool {
    trace!("session::owns_range: branch={branch} base={base} head={head}");
    let list = |arguments: &[&str]| targets::history(folder, arguments).unwrap_or_default();
    let result = start(folder, branch).is_some_and(|start| {
        let own = list(&["rev-list", "--first-parent", "--ancestry-path", &format!("{start}..{head}")]);
        let own: HashSet<&str> = own.lines().collect();
        let outgoing = list(&["rev-list", &format!("{base}..{head}")]);
        !outgoing.is_empty() && outgoing.lines().all(|id| own.contains(id))
    });
    trace!("session::owns_range: result={result}");
    result
}

/// Pin the commits that a session's branch would push.
///
/// Parameters: path - session checkout; primary - main checkout; exact - review only this
///     checkout, and only commits made on its branch.
/// Returns: the review, or nothing when there is nothing to push or a part is unclear.
pub fn review(path: &Path, primary: &Path, exact: bool) -> Option<Review> {
    trace!("session::review: path={} primary={} exact={exact}", path.display(), primary.display());
    // One read of all refs keeps the branch, its head and its base consistent.
    let mut seen = Repository::read(path)?;
    let first = seen.current().map(|(_, head)| head).or_else(|| commit(path, "HEAD"))?;
    if !seen.is_unpublished(&first) {
        trace!("session::review: result=None");
        return None;
    }
    // The task may be merged already while its checkout is still open.
    let merged = path != primary && !exact && contains(primary, &first, "HEAD");
    let folder = if merged { primary } else { path };
    if merged {
        seen = Repository::read(primary)?;
    }
    let (branch, head) = seen.current()?;
    let target = seen.target(&branch, LISTED, true)?;
    let base = target.base_id.as_deref()?;
    // Listed refs are already commit IDs.
    let base = if base.starts_with("refs/") { commit(folder, base)? } else { base.to_owned() };
    let fingerprint = fingerprint(folder, &target.remote_name)?;
    let allowed = !exact || path == primary || owns_range(folder, &branch, &base, &head);
    let result = allowed.then(|| Review { path: folder.to_owned(), base, head, fingerprint, target });
    trace!("session::review: result={result:?}");
    result
}

/// Check that an approval still describes the branch and its destination.
///
/// Parameters: approved - what the user approved.
/// Returns: the commit the remote branch must still have, empty when it must not exist;
///     or why the push is refused.
fn expected(approved: &Approved) -> Result<String, &'static str> {
    trace!("session::expected: approved={approved:?}");
    let folder = &approved.repo_path;
    let reviewed = [
        &approved.push_remote,
        &approved.push_ref,
        &approved.review_remote_fingerprint,
        &approved.review_base,
        &approved.review_head,
    ];
    let result = if approved.behind > 0 {
        Err("Update this branch from its push target before pushing.")
    } else if reviewed.iter().any(|value| value.is_empty()) {
        Err("This branch has no pinned review and push target.")
    } else if query(folder, &["branch", "--show-current"]).as_ref() != Some(&approved.branch_name)
        || commit(folder, "HEAD").as_ref() != Some(&approved.review_head)
    {
        Err("The branch changed. Open REVIEW again before pushing.")
    } else if fingerprint(folder, &approved.push_remote).as_ref() != Some(&approved.review_remote_fingerprint) {
        Err("The push destination changed. Open REVIEW again before pushing.")
    } else if !contains(folder, &approved.review_base, &approved.review_head) {
        Err("The branch no longer continues the reviewed commits. Open REVIEW again before pushing.")
    } else {
        let name = approved.push_ref.strip_prefix("refs/heads/").unwrap_or(&approved.push_ref);
        match commit(folder, &format!("refs/remotes/{}/{name}", approved.push_remote)) {
            // A new branch: its base is already on another remote branch.
            None => Ok(String::new()),
            Some(now) if now == approved.review_base || now == approved.review_head => Ok(now),
            Some(_) => Err("The remote branch changed. Open REVIEW again before pushing."),
        }
    };
    trace!("session::expected: result={result:?}");
    result
}

/// Push exactly the approved commits.
///
/// The remote must still have the commit the review started from. Otherwise commits
/// that the user never saw could be published along with the approved ones.
///
/// Parameters: approved - what the user approved.
/// Returns: the outcome.
pub fn push(approved: &Approved) -> Outcome {
    trace!("session::push: approved={approved:?}");
    let result = match expected(approved) {
        Err(reason) => Outcome { ok: false, detail: reason.into() },
        Ok(now) => {
            let lease = format!("--force-with-lease={}:{now}", approved.push_ref);
            let refs = format!("{}:{}", approved.review_head, approved.push_ref);
            let arguments =
                ["-c", "push.followTags=false", "push", &lease, "--", &approved.push_remote, &refs];
            match command::run("git", &approved.repo_path, &arguments, PUSH_LIMIT) {
                Ok(_) => Outcome { ok: true, detail: "ok".into() },
                Err(error) if REJECTED.iter().any(|words| error.to_lowercase().contains(words)) => Outcome {
                    ok: false,
                    detail: "The remote branch changed. Fetch it and open REVIEW again before pushing.".into(),
                },
                Err(error) => Outcome { ok: false, detail: error.trim().chars().take(SHOWN).collect() },
            }
        }
    };
    trace!("session::push: ok={}", result.ok);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::project::fixture::{git, repository};

    /// Approve a review as the user would.
    ///
    /// Parameters: review - what was shown.
    /// Returns: the approval.
    fn approve(review: &Review) -> Approved {
        trace!("approve: review={review:?}");
        let result = Approved {
            repo_path: review.path.clone(),
            branch_name: review.target.branch_name.clone(),
            push_remote: review.target.remote_name.clone(),
            push_ref: review.target.remote_ref.clone(),
            review_remote_fingerprint: review.fingerprint.clone(),
            review_base: review.base.clone(),
            review_head: review.head.clone(),
            behind: review.target.behind,
        };
        trace!("approve: result={result:?}");
        result
    }

    /// Add an empty commit.
    ///
    /// Parameters: folder - checkout; name - subject.
    /// Returns: its ID.
    fn add(folder: &Path, name: &str) -> String {
        trace!("add: name={name}");
        git(folder, &["commit", "-q", "--allow-empty", "-m", name]);
        let result = commit(folder, "HEAD").unwrap();
        trace!("add: result={result}");
        result
    }

    /// Publish reviewed commits only, and refuse when either side changed afterwards.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn pushes_only_the_reviewed_range() {
        trace!("pushes_only_the_reviewed_range: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        git(root.path(), &["init", "-q", "--bare", "-b", "master", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        let first = commit(&folder, "HEAD").unwrap();
        let second = add(&folder, "second");
        git(&folder, &["push", "-q", "-u", "origin", "master"]);
        let remote = root.path().join("remote");
        let there = |name: &str| commit(&remote, name);
        assert!(review(&folder, &folder, false).is_none(), "nothing to push");

        let third = add(&folder, "third");
        let approved = approve(&review(&folder, &folder, false).unwrap());
        assert_eq!((&approved.review_base, &approved.review_head), (&second, &third));

        // A rewound remote would also receive the unreviewed second commit.
        git(&remote, &["update-ref", "refs/heads/master", &first]);
        assert!(!push(&approved).ok);
        assert_eq!(there("master"), Some(first));
        git(&remote, &["update-ref", "refs/heads/master", &second]);

        // A commit made after the review is not approved.
        let fourth = add(&folder, "fourth");
        assert!(!push(&approved).ok);
        assert_eq!(there("master"), Some(second.clone()));
        git(&folder, &["reset", "-q", "--hard", &third]);

        // A range that does not continue the remote never replaces it.
        let unrelated = Approved { review_base: fourth, ..approved.clone() };
        assert!(!push(&unrelated).ok);
        let elsewhere = Approved { review_remote_fingerprint: "0".into(), ..approved.clone() };
        assert!(!push(&elsewhere).ok);
        assert!(!push(&Approved { behind: 1, ..approved.clone() }).ok);
        assert_eq!(there("master"), Some(second));

        assert_eq!(push(&approved), Outcome { ok: true, detail: "ok".into() });
        assert_eq!(there("master"), Some(third.clone()));
        assert!(push(&approved).ok, "repeating a finished push is harmless");

        // A new branch is refused when somebody else created it meanwhile.
        git(&folder, &["switch", "-q", "-c", "task"]);
        let task = add(&folder, "task");
        let approved = approve(&review(&folder, &folder, false).unwrap());
        assert_eq!(approved.review_base, third);
        git(&remote, &["update-ref", "refs/heads/task", &third]);
        assert!(!push(&approved).ok);
        git(&remote, &["update-ref", "-d", "refs/heads/task"]);
        assert!(push(&approved).ok);
        assert_eq!(there("task"), Some(task));
        trace!("pushes_only_the_reviewed_range: result=()");
    }
}
