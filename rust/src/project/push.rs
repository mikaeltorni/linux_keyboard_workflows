//! Pushes one approved branch, after checking that the approval still holds.

use super::{query, worktrees};
use crate::command;
use crate::trace;
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Longest wait for one push.
const LIMIT: Duration = Duration::from_secs(120);
/// Most characters of an error to show.
const SHOWN: usize = 300;

/// An approved push. Without a branch, Git's own push settings apply.
#[derive(Deserialize)]
pub struct Request {
    path: PathBuf,
    branch: Option<String>,
    remote: Option<String>,
    target: Option<String>,
    set_upstream: bool,
    behind: i64,
    /// The branch must still be the one checked out.
    require_current: bool,
}

/// How a push ended.
#[derive(Serialize, Debug, PartialEq)]
pub struct Outcome {
    /// Short name of the outcome, for the log.
    pub code: &'static str,
    pub ok: bool,
    pub detail: String,
}

/// Find the reason not to push.
///
/// Parameters: request - approved push.
/// Returns: the name of the reason and a message, or nothing when it may go.
fn refusal(request: &Request) -> Option<(&'static str, String)> {
    trace!("push::refusal: path={} branch={:?}", request.path.display(), request.branch);
    let folder = &request.path;
    let branch = request.branch.as_deref().filter(|name| !name.is_empty());
    let given = |text: &Option<String>| text.as_deref().is_some_and(|text| !text.is_empty());
    let result = if request.behind > 0 {
        Some((
            "blocked_behind",
            format!(
                "{} is {} commit(s) behind its push target; update it before pushing.",
                branch.unwrap_or("The branch"),
                request.behind
            ),
        ))
    } else if !worktrees::is_primary(folder) {
        Some((
            "blocked_linked_worktree",
            "Pushing from linked worktrees is disabled. Use the primary project checkout.".into(),
        ))
    } else if request.require_current
        && (branch.is_none() || query(folder, &["branch", "--show-current"]).as_deref() != branch)
    {
        Some((
            "blocked_current_branch_changed",
            "The current branch changed after scanning. Use the push hotkey again.".into(),
        ))
    } else if let Some(branch) = branch {
        let commit = format!("refs/heads/{branch}^{{commit}}");
        if query(folder, &["rev-parse", "--verify", &commit]).is_none_or(|id| id.is_empty()) {
            Some((
                "blocked_stale_branch",
                "The selected local branch no longer exists. Rescan before pushing.".into(),
            ))
        } else {
            match worktrees::linked_branches(folder) {
                None => Some((
                    "blocked_unknown_worktree_state",
                    "Cannot verify linked worktree ownership for this branch. Rescan before pushing."
                        .into(),
                )),
                Some(linked) if linked.contains(branch) => Some((
                    "blocked_linked_worktree_branch",
                    "This branch is checked out in a linked worktree, where pushing is disabled."
                        .into(),
                )),
                Some(_) if !given(&request.remote) || !given(&request.target) => Some((
                    "blocked_missing_target",
                    "The selected branch has no explicit remote target. Rescan before pushing."
                        .into(),
                )),
                Some(_) => None,
            }
        }
    } else {
        None
    };
    trace!("push::refusal: result={result:?}");
    result
}

/// Push an approved branch, or say why it was not pushed.
///
/// Parameters: request - approved push.
/// Returns: the outcome.
pub fn run(request: &Request) -> Outcome {
    trace!("push::run: path={}", request.path.display());
    let result = if let Some((code, detail)) = refusal(request) {
        Outcome { code, ok: false, detail }
    } else {
        let mut arguments = vec!["push".to_owned()];
        if let (Some(branch), Some(remote), Some(target)) =
            (&request.branch, &request.remote, &request.target)
        {
            if request.set_upstream {
                arguments.push("--set-upstream".to_owned());
            }
            arguments.extend([remote.clone(), format!("refs/heads/{branch}:{target}")]);
        }
        let arguments: Vec<&str> = arguments.iter().map(String::as_str).collect();
        match command::run("git", Path::new(&request.path), &arguments, LIMIT) {
            Ok(_) => Outcome { code: "done", ok: true, detail: "ok".to_owned() },
            Err(error) => {
                Outcome { code: "failed", ok: false, detail: error.chars().take(SHOWN).collect() }
            }
        }
    };
    trace!("push::run: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Push to a real remote, and refuse when the approval no longer holds.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn pushes_only_what_was_approved() {
        trace!("pushes_only_what_was_approved: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        git(root.path(), &["init", "-q", "--bare", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        git(&folder, &["branch", "side"]);
        let request = |branch: &str| Request {
            path: folder.clone(),
            branch: Some(branch.to_owned()),
            remote: Some("origin".to_owned()),
            target: Some("refs/heads/there".to_owned()),
            set_upstream: true,
            behind: 0,
            require_current: false,
        };
        let there = || query(&root.path().join("remote"), &["rev-parse", "refs/heads/there"]);
        for (code, refused) in [
            ("blocked_behind", Request { behind: 1, ..request("side") }),
            ("blocked_current_branch_changed", Request { require_current: true, ..request("side") }),
            ("blocked_stale_branch", request("gone")),
            ("blocked_missing_target", Request { target: None, ..request("side") }),
        ] {
            let outcome = run(&refused);
            assert_eq!((outcome.code, outcome.ok), (code, false));
        }
        assert_eq!(there(), None);
        assert_eq!(run(&request("side")), Outcome { code: "done", ok: true, detail: "ok".into() });
        assert_eq!(there(), query(&folder, &["rev-parse", "side"]));
        assert_eq!(
            query(&folder, &["config", "branch.side.merge"]).as_deref(),
            Some("refs/heads/there")
        );
        let failed = run(&Request { remote: Some("../missing".into()), ..request("side") });
        assert_eq!((failed.code, failed.ok), ("failed", false));
        assert!(failed.detail.contains("missing"), "{}", failed.detail);
        trace!("pushes_only_what_was_approved: result=()");
    }
}
