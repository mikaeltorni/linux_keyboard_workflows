//! Pushes approved commits, and nothing else.
use super::{approvals, history, Destination};
use crate::command;
use crate::trace;
use serde::Serialize;
use std::path::Path;
use std::time::Duration;

/// Longest wait for a push.
pub const PUSH_LIMIT: Duration = Duration::from_secs(120);
/// Longest wait for a fetch.
const FETCH_LIMIT: Duration = Duration::from_secs(12);
/// Git's words for a remote that moved.
pub const REJECTED: [&str; 4] = ["stale info", "fetch first", "non-fast-forward", "[rejected]"];

/// How a push ended.
#[derive(Serialize, Debug, PartialEq)]
pub struct Outcome {
    pub ok: bool,
    pub detail: String,
}

/// Fetch only the default branch, without asking for credentials.
///
/// Parameters: place - destination.
/// Returns: the refreshed destination, or nothing when the fetch failed.
pub fn refresh(place: &Destination) -> Option<Destination> {
    trace!("publish::refresh: place={place:?}");
    let refs = format!("+{}:{}", place.reference, place.tracking_ref);
    let arguments = [
        "GIT_TERMINAL_PROMPT=0", "git", "fetch", "--no-tags", "--no-write-fetch-head",
        "--no-recurse-submodules", "--", &place.remote, &refs,
    ];
    let result = command::run("env", Path::new(&place.path), &arguments, FETCH_LIMIT)
        .ok()
        .and_then(|_| Destination::read(&place.path, &place.declared));
    trace!("publish::refresh: result={result:?}");
    result
}

/// Publish up to a commit when the user approved everything before it.
///
/// The lease makes Git refuse when the remote is not at the reviewed commit.
///
/// Parameters: place - destination; tip - last commit to publish.
/// Returns: the outcome.
pub fn publish(place: &Destination, tip: &str) -> Outcome {
    trace!("publish::publish: place={place:?} tip={tip}");
    let result = if approvals::missing(place, tip).is_some_and(|waiting| waiting.is_empty()) {
        let lease = format!("--force-with-lease={}:{}", place.reference, place.published);
        let refs = format!("{tip}:{}", place.reference);
        let arguments = ["-c", "push.followTags=false", "push", &lease, "--", &place.remote, &refs];
        match command::run("git", Path::new(&place.path), &arguments, PUSH_LIMIT) {
            Ok(_) => Outcome { ok: true, detail: "ok".into() },
            Err(error) if REJECTED.iter().any(|words| error.to_lowercase().contains(words)) => rejected(place, tip),
            Err(_) => {
                Outcome { ok: false, detail: "Git push failed. Refresh the default branch and retry.".into() }
            }
        }
    } else {
        Outcome { ok: false, detail: "Review earlier default-branch deliveries before pushing this one.".into() }
    };
    trace!("publish::publish: result={result:?}");
    result
}

/// Explain a push that the remote refused.
///
/// Parameters: place - destination before the push; tip - refused commit.
/// Returns: the outcome, which succeeds when the remote already has the commit.
fn rejected(place: &Destination, tip: &str) -> Outcome {
    trace!("publish::rejected: place={place:?} tip={tip}");
    let target = format!("{}/{}", place.remote, place.branch());
    let now = refresh(place);
    let result = match now {
        Some(now) if history::is_ancestor(&now, tip, &now.published) == Some(true) => {
            Outcome { ok: true, detail: "Already published".into() }
        }
        Some(now) if history::is_diverged(&now) => {
            Outcome { ok: false, detail: format!("Diverged from {target} — rebase before pushing") }
        }
        _ => Outcome {
            ok: false,
            detail: format!("Remote {target} changed. Refresh the default branch and retry."),
        },
    };
    trace!("publish::rejected: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::Reviewed;
    use super::*;
    use crate::project::fixture::{git, repository};
    use crate::project::query;

    /// Create a checkout whose bare remote has its first commit.
    ///
    /// Parameters: root - empty folder.
    /// Returns: the checkout path.
    fn published(root: &Path) -> String {
        trace!("published: root={}", root.display());
        let folder = root.join("app");
        repository(&folder);
        git(root, &["init", "-q", "--bare", "-b", "master", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        git(&folder, &["push", "-q", "-u", "origin", "master"]);
        let result = folder.to_str().unwrap().to_owned();
        trace!("published: result={result}");
        result
    }

    /// Describe a review of one range.
    ///
    /// Parameters: place - destination; base - first parent; tip - reviewed commit.
    /// Returns: the reviewed range.
    fn review(place: &Destination, base: &str, tip: &str) -> Reviewed {
        trace!("review: base={base} tip={tip}");
        let result = Reviewed {
            delivery_repo: place.path.clone(),
            push_remote: place.remote.clone(),
            push_ref: place.reference.clone(),
            review_remote_fingerprint: place.fingerprint.clone(),
            review_base: base.into(),
            review_head: tip.into(),
            delivery_head: tip.into(),
        };
        trace!("review: result={result:?}");
        result
    }

    /// Publish only an unbroken run of approved commits.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn never_publishes_an_unapproved_commit() {
        trace!("never_publishes_an_unapproved_commit: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let path = published(root.path());
        let folder = Path::new(&path);
        for name in ["one", "two", "three"] {
            git(folder, &["commit", "-q", "--allow-empty", "-m", name]);
        }
        let place = Destination::read(&path, "").unwrap();
        let steps = history::deliveries(&place);
        assert_eq!(steps.len(), 3);
        let remote = || query(&root.path().join("remote"), &["rev-parse", "master"]).unwrap();

        // Approving the second commit does not approve the first.
        assert!(approvals::record(&review(&place, &steps[1].0, &steps[1].1), ""));
        assert_eq!(approvals::missing(&place, &steps[1].1), Some(vec![steps[0].1.clone()]));
        assert!(!publish(&place, &steps[1].1).ok);
        assert_eq!(remote(), place.published);

        // The third commit stays local after the first two are published.
        assert!(approvals::record(&review(&place, &steps[0].0, &steps[0].1), ""));
        assert!(!publish(&place, &steps[2].1).ok);
        assert!(!publish(&place, "HEAD").ok);
        assert_eq!(remote(), place.published);
        assert!(publish(&place, &steps[1].1).ok);
        assert_eq!(remote(), steps[1].1);
        trace!("never_publishes_an_unapproved_commit: result=()");
    }

    /// Refuse when the destination or the remote changed after the review.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn refuses_a_changed_destination() {
        trace!("refuses_a_changed_destination: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let path = published(root.path());
        let folder = Path::new(&path);
        git(root.path(), &["clone", "-q", "remote", "other"]);
        git(folder, &["commit", "-q", "--allow-empty", "-m", "mine"]);
        let place = Destination::read(&path, "").unwrap();
        let approved = review(&place, &place.published, &place.head);
        assert!(approvals::record(&approved, ""));

        // Another computer pushed first, so its commit must survive.
        let other = root.path().join("other");
        git(&other, &["commit", "-q", "--allow-empty", "-m", "theirs"]);
        git(&other, &["push", "-q", "origin", "master"]);
        let theirs = query(&other, &["rev-parse", "HEAD"]);
        let refused = publish(&place, &place.head);
        assert!(!refused.ok && refused.detail.starts_with("Diverged"), "{refused:?}");
        assert_eq!(query(&root.path().join("remote"), &["rev-parse", "master"]), theirs);

        // An approval belongs to one address and is not carried to another.
        git(root.path(), &["init", "-q", "--bare", "elsewhere"]);
        git(folder, &["remote", "set-url", "--push", "origin", "../elsewhere"]);
        assert!(!approvals::record(&approved, ""));
        let moved = Destination::read(&path, "").unwrap();
        assert!(approvals::read(&moved).is_empty());
        trace!("refuses_a_changed_destination: result=()");
    }
}
