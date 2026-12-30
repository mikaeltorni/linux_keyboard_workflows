//! Tests for saved push request retirement, publication, and conflict clearing.
use super::*;
use crate::project::fixture::{git, repository};
use std::path::PathBuf;

/// Create a primary checkout connected to a bare `origin/master` remote.
///
/// Parameters: root - temporary workspace directory.
/// Returns: the primary checkout path and its initial destination.
fn setup_repo(root: &Path) -> (PathBuf, Destination) {
    trace!("setup_repo: root={}", root.display());
    let folder = root.join("app");
    repository(&folder);
    git(root, &["init", "-q", "--bare", "-b", "master", "remote"]);
    git(&folder, &["remote", "add", "origin", "../remote"]);
    git(&folder, &["push", "-q", "-u", "origin", "master"]);
    let place = Destination::read(folder.to_str().unwrap(), "").unwrap();
    trace!("setup_repo: result={}", folder.display());
    (folder, place)
}

/// Build a worktree review descriptor targeting the given destination.
///
/// Parameters: place - pinned destination; base - reviewed base commit; head - reviewed tip.
/// Returns: the worktree review descriptor with an empty `delivery_head`.
fn worktree_review(place: &Destination, base: &str, head: &str) -> Reviewed {
    trace!("worktree_review: base={base} head={head}");
    let result = Reviewed {
        delivery_repo: place.path.clone(),
        push_remote: place.remote.clone(),
        push_ref: place.reference.clone(),
        review_remote_fingerprint: place.fingerprint.clone(),
        review_base: base.to_owned(),
        review_head: head.to_owned(),
        delivery_head: String::new(),
    };
    trace!("worktree_review: result={result:?}");
    result
}

/// Publish a reviewed worktree after its merge, but not a merge that changed it.
///
/// Parameters: none.
/// Returns: nothing.
#[test]
fn publishes_only_an_unchanged_merge() {
    trace!("publishes_only_an_unchanged_merge: parameters=none");
    for altered in [false, true] {
        let root = tempfile::tempdir().unwrap();
        let (folder, place) = setup_repo(root.path());
        git(&folder, &["switch", "-qc", "task"]);
        std::fs::write(folder.join("task.txt"), "reviewed\n").unwrap();
        git(&folder, &["add", "."]);
        git(&folder, &["commit", "-qm", "task"]);
        let path = folder.to_str().unwrap();
        let head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
        assert_eq!(save(&worktree_review(&place, &place.published, &head), ""), Ok(true));
        assert_eq!(advance(path, "", None), None, "not merged yet");

        git(&folder, &["switch", "-q", "master"]);
        git(&folder, &["merge", "-q", "--no-ff", "--no-commit", "task"]);
        if altered {
            std::fs::write(folder.join("task.txt"), "never reviewed\n").unwrap();
            git(&folder, &["add", "."]);
        }
        git(&folder, &["commit", "-qm", "merge"]);
        let merge = query(&folder, &["rev-parse", "HEAD"]).unwrap();
        let remote = || query(&root.path().join("remote"), &["rev-parse", "master"]).unwrap();
        assert_eq!(advance(path, "", Some(&[])), None, "request is outside this batch");
        assert_eq!(remote(), place.published);
        if altered {
            assert_eq!(advance(path, "", None), None);
            assert_eq!(remote(), place.published);
            assert_eq!(pending(path, "").unwrap().1.blockers, [merge]);
        } else {
            assert_eq!(advance(path, "", None), Some(merge.clone()));
            assert_eq!(remote(), merge);
            assert!(!any(path), "the finished request is deleted");
        }
    }
    trace!("publishes_only_an_unchanged_merge: result=()");
}

/// Retire a worktree request whose exact tree change is already published via another commit.
///
/// Parameters: none.
/// Returns: nothing.
#[test]
fn retires_worktree_request_already_published_with_same_tree() {
    trace!("retires_worktree_request_already_published_with_same_tree: parameters=none");
    let root = tempfile::tempdir().unwrap();
    let (folder, place) = setup_repo(root.path());
    let path = folder.to_str().unwrap();
    git(&folder, &["switch", "-qc", "task"]);
    std::fs::write(folder.join("task.txt"), "reviewed\n").unwrap();
    git(&folder, &["add", "task.txt"]);
    git(&folder, &["commit", "-qm", "task change"]);
    let head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    assert_eq!(save(&worktree_review(&place, &place.published, &head), ""), Ok(true));

    // Apply the exact same patch on master under a different commit SHA and publish it.
    git(&folder, &["switch", "-q", "master"]);
    std::fs::write(folder.join("task.txt"), "reviewed\n").unwrap();
    git(&folder, &["add", "task.txt"]);
    git(&folder, &["commit", "-qm", "equivalent master change"]);
    git(&folder, &["push", "-q", "origin", "master"]);

    let (_, state) = pending(path, "").unwrap();
    assert!(state.requests.is_empty(), "already-published patch should drop out of pending");
    assert_eq!(advance(path, "", None), None);
    assert!(!any(path), "already-published worktree request should be deleted on advance");
    trace!("retires_worktree_request_already_published_with_same_tree: result=()");
}

/// Keep empty worktree requests and requests whose base is not yet on the published branch.
///
/// Parameters: none.
/// Returns: nothing.
#[test]
fn keeps_empty_and_unpublished_base_worktree_requests() {
    trace!("keeps_empty_and_unpublished_base_worktree_requests: parameters=none");
    let root = tempfile::tempdir().unwrap();
    let (folder, place) = setup_repo(root.path());
    let path = folder.to_str().unwrap();

    git(&folder, &["switch", "-qc", "empty-task"]);
    git(&folder, &["commit", "-q", "--allow-empty", "-m", "intentional empty commit"]);
    let empty_head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    assert_eq!(save(&worktree_review(&place, &place.published, &empty_head), ""), Ok(true));

    git(&folder, &["switch", "-q", "master"]);
    git(&folder, &["switch", "-qc", "unpublished-base"]);
    std::fs::write(folder.join("base.txt"), "base\n").unwrap();
    git(&folder, &["add", "base.txt"]);
    git(&folder, &["commit", "-qm", "unpushed base"]);
    let unpushed_base = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    std::fs::write(folder.join("child.txt"), "child\n").unwrap();
    git(&folder, &["add", "child.txt"]);
    git(&folder, &["commit", "-qm", "child"]);
    let child_head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    assert_eq!(save(&worktree_review(&place, &unpushed_base, &child_head), ""), Ok(true));

    let (_, state) = pending(path, "").unwrap();
    assert!(state.requests.contains(&empty_head));
    assert!(state.requests.contains(&child_head));
    assert_eq!(advance(path, "", None), None);
    assert!(any(path));
    assert!(pending(path, "").unwrap().1.requests.contains(&empty_head));
    assert!(pending(path, "").unwrap().1.requests.contains(&child_head));
    trace!("keeps_empty_and_unpublished_base_worktree_requests: result=()");
}

/// Clear only conflicting worktree requests when not diverged, keeping other refs and approvals.
///
/// Parameters: none.
/// Returns: nothing.
#[test]
fn clears_only_conflicting_worktree_requests_when_not_diverged() {
    trace!("clears_only_conflicting_worktree_requests_when_not_diverged: parameters=none");
    let root = tempfile::tempdir().unwrap();
    let (folder, place) = setup_repo(root.path());
    let path = folder.to_str().unwrap();

    git(&folder, &["switch", "-qc", "conflict-task"]);
    std::fs::write(folder.join("file.txt"), "conflict\n").unwrap();
    git(&folder, &["add", "file.txt"]);
    git(&folder, &["commit", "-qm", "conflict change"]);
    let conflict_head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    assert_eq!(save(&worktree_review(&place, &place.published, &conflict_head), ""), Ok(true));

    git(&folder, &["switch", "-q", "master"]);
    git(&folder, &["switch", "-qc", "clean-task"]);
    std::fs::write(folder.join("other.txt"), "clean\n").unwrap();
    git(&folder, &["add", "other.txt"]);
    git(&folder, &["commit", "-qm", "clean change"]);
    let clean_head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    assert_eq!(save(&worktree_review(&place, &place.published, &clean_head), ""), Ok(true));

    git(&folder, &["switch", "-q", "master"]);
    std::fs::write(folder.join("file.txt"), "master\n").unwrap();
    git(&folder, &["add", "file.txt"]);
    git(&folder, &["commit", "-qm", "master edit"]);
    let master_head = query(&folder, &["rev-parse", "HEAD"]).unwrap();
    let merged_review = Reviewed {
        delivery_head: master_head.clone(),
        ..worktree_review(&place, &place.published, &master_head)
    };
    assert_eq!(save(&merged_review, ""), Ok(true));
    let approvals_before = query(&folder, &["for-each-ref", "refs/acc/review/"]).unwrap();
    assert!(!approvals_before.is_empty());

    assert!(clear_diverged(path, ""));
    let remaining = pending(path, "").unwrap().1.requests;
    assert!(!remaining.contains(&conflict_head));
    assert!(remaining.contains(&clean_head));
    assert!(remaining.contains(&master_head));
    assert_eq!(query(&folder, &["for-each-ref", "refs/acc/review/"]).unwrap(), approvals_before);
    assert!(!clear_diverged(path, ""));
    trace!("clears_only_conflicting_worktree_requests_when_not_diverged: result=()");
}
