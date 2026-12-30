"""Regressions for CLI review starting selection and completing review-only ranges."""

from __future__ import annotations

import os
import stat
import subprocess
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.code_review.models import LocalRange, ReviewPosition
from src.code_review.repository import GitReviewRepository
from src.code_review.resume import ReviewStateStore
from src.hotkey import notes_mode_push as push_module
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.default_branch_review import record_default_review
from src.notes.project_unpushed import build_session_review_candidates
from tests.test_acc_terminal_review import _git, _group_cells
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review_support import deliveries  # noqa: F401


def _init_repo(root):
    """Create a minimal Git repository with one initial commit.

    Parameters: root - directory to initialize as a Git repository.
    Returns: initial commit SHA on main.
    """
    print(f"root={root}")
    root.mkdir(parents=True, exist_ok=True)
    _git(root, "init", "-b", "main")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.com")
    (root / "script.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    _git(root, "add", "script.sh")
    _git(root, "commit", "-m", "initial")
    head = _git(root, "rev-parse", "HEAD")
    print(head)
    return head


def _add_local_worktree(source, path, branch, *, mode_only=False, filename="note.txt", text="change\n"):
    """Add a linked worktree with one local commit that has no push target.

    Parameters: source - main repository checkout; path - new linked worktree path;
        branch - branch name; mode_only - commit only an executable bit change (+0 -0);
        filename - edited file when not mode_only; text - content written to filename.
    Returns: tuple of (review_base, review_head).
    """
    print(f"source={source} path={path} branch={branch} mode_only={mode_only} filename={filename}")
    _git(source, "worktree", "add", "-b", branch, str(path))
    base = _git(path, "rev-parse", "HEAD")
    if mode_only:
        target = path / "script.sh"
        os.chmod(target, target.stat().st_mode | stat.S_IXUSR)
        _git(path, "add", "script.sh")
        _git(path, "commit", "-m", f"chmod {branch}")
    else:
        (path / filename).write_text(text, encoding="utf-8")
        _git(path, "add", filename)
        _git(path, "commit", "-m", f"edit {branch}")
    head = _git(path, "rev-parse", "HEAD")
    result = (base, head)
    print(result)
    return result


def _open_real_cli_review(tmp_path, monkeypatch, paths, *, state_store=None):
    """Open F3 CLI review on real Git worktrees with isolated state storage.

    Parameters: tmp_path - isolated root; monkeypatch - ACC snapshot isolation;
        paths - ordered edited worktree paths; state_store - optional ReviewStateStore to reuse.
    Returns: tuple of (reviewer, overlay, state_store, submitted).
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} paths={len(paths)} state_store={state_store}")
    monkeypatch.setattr(push_module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-cli", "note_id": "cli-736", "review_worktrees": [str(p) for p in paths]}],
    })
    monkeypatch.setattr(push_module, "snapshot_is_fresh", lambda _: True)
    reviewer, overlay, *_ = _controller(tmp_path)
    reviewer.repository = GitReviewRepository()
    store = state_store or ReviewStateStore(tmp_path / "state" / "code-review.json")
    reviewer.state_store = store
    submitted = []
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = reviewer
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._acc_candidate_is_vibe = lambda _: False
    notes._record_acc_review = Mock()
    notes._push_acc_reviewed_candidate = submitted.append
    notes.open_acc_session_review("cli-736")
    result = (reviewer, overlay, store, submitted)
    print(f"active={reviewer.active} submitted={len(submitted)}")
    return result


@pytest.mark.parametrize("scenario", ["stale_local", "complete_local", "mismatched_head", "all_complete"])
def test_acc_review_starts_at_first_pending_not_old_or_complete_local_range(tmp_path, monkeypatch, scenario):
    """Start at the first pending worktree instead of jumping to an old, stale, or complete local range.

    Parameters: tmp_path - isolated repository root; monkeypatch - snapshot isolation;
        scenario - saved-state case exercising resume_patches selection.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} scenario={scenario}")
    primary, remote = tmp_path / "primary", tmp_path / "remote"
    _init_repo(primary)
    remote.mkdir()
    _git(remote, "init", "--bare", "-b", "main")
    _git(primary, "remote", "add", "origin", str(remote))
    _git(primary, "push", "-u", "origin", "main")

    local_repo = tmp_path / "codex"
    _init_repo(local_repo)

    wt_push = tmp_path / "wt-push"
    push_base, push_head = _add_local_worktree(primary, wt_push, "feat/push", filename="first.txt", text="pushable\n")
    wt_local_a = tmp_path / "wt-local-a"
    a_base, a_head = _add_local_worktree(local_repo, wt_local_a, "chore/perms", mode_only=True)
    wt_local_b = tmp_path / "wt-local-b"
    b_base, b_head = _add_local_worktree(local_repo, wt_local_b, "fix/traces", filename="trace.py", text="trace\n")

    store = ReviewStateStore(tmp_path / "state" / "code-review.json")
    if scenario == "stale_local":
        paths = (wt_push, wt_local_a, wt_local_b)
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_b), file_path="trace.py",
            line_index=0, reviewed_files=(), mode="push", branch="fix/traces",
            snapshot=f"{b_base}:{b_head}", review_base=b_base,
        ))
        expected_root = wt_push
    elif scenario == "complete_local":
        paths = (wt_push, wt_local_a, wt_local_b)
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_a), file_path="script.sh",
            line_index=0, reviewed_files=("script.sh",), mode="push", branch="chore/perms",
            snapshot=f"{a_base}:{a_head}", review_base=a_base,
        ))
        expected_root = wt_push
    elif scenario == "mismatched_head":
        paths = (wt_push, wt_local_a, wt_local_b)
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_b), file_path="trace.py",
            line_index=0, reviewed_files=(), mode="push", branch="fix/traces",
            snapshot=f"{b_base}:{'0' * 40}", review_base=b_base,
        ))
        expected_root = wt_push
    else:
        paths = (wt_local_a, wt_local_b)
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_a), file_path="script.sh",
            line_index=0, reviewed_files=("script.sh",), mode="push", branch="chore/perms",
            snapshot=f"{a_base}:{a_head}", review_base=a_base,
        ))
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_b), file_path="trace.py",
            line_index=0, reviewed_files=("trace.py",), mode="push", branch="fix/traces",
            snapshot=f"{b_base}:{b_head}", review_base=b_base,
        ))
        expected_root = wt_local_a

    reviewer, overlay, _, _ = _open_real_cli_review(tmp_path, monkeypatch, paths, state_store=store)
    assert reviewer.active
    assert reviewer.workspace.root == expected_root
    if scenario == "all_complete":
        assert "WORKTREES 1/2" in overlay.last_text()
        assert "Total left · 0 commits" in overlay.last_text()
    reviewer.close()
    print(None)


@pytest.mark.parametrize("finish_key", [ecodes.KEY_RIGHT, ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
@pytest.mark.parametrize("worktree_count", [1, 3])
def test_review_only_local_ranges_finish_on_right_or_enter_including_mode_only_delta(
    tmp_path, monkeypatch, finish_key, worktree_count,
):
    """Finish review-only worktrees (including +0 -0 mode-only files) with Right or Enter instead of looping.

    Parameters: tmp_path - isolated repo root; monkeypatch - snapshot isolation;
        finish_key - completion key (Right, Enter, or Keypad Enter); worktree_count - 1 or 3 local ranges.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} finish_key={finish_key} worktree_count={worktree_count}")
    local_repo = tmp_path / "codex"
    _init_repo(local_repo)
    wt_mode = tmp_path / "codex_chore-perms"
    _add_local_worktree(local_repo, wt_mode, "chore/perms", mode_only=True)
    if worktree_count == 1:
        # Single local range needs a second path in snapshot or direct open_for_unpushed_project.
        wt_paths = (wt_mode,)
        local = LocalRange(
            repo_path=str(wt_mode), project_name="codex", branch_name="chore/perms",
            review_base=_git(wt_mode, "rev-parse", "HEAD~1"),
            review_head=_git(wt_mode, "rev-parse", "HEAD"), count=1,
        )
        reviewer, overlay, *_ = _controller(tmp_path)
        reviewer.repository = GitReviewRepository()
        store = ReviewStateStore(tmp_path / "state" / "code-review.json")
        reviewer.state_store = store
        submitted = []
        reviewer.open_for_unpushed_project(
            local, on_push=submitted.append, on_reviewed=Mock(), on_close=lambda: None,
        )
    else:
        wt_one = tmp_path / "codex_fix-one"
        wt_two = tmp_path / "codex_fix-two"
        _add_local_worktree(local_repo, wt_one, "fix/one", filename="one.py", text="one\n")
        _add_local_worktree(local_repo, wt_two, "fix/two", filename="two.py", text="two\n")
        wt_paths = (wt_one, wt_two, wt_mode)
        reviewer, overlay, store, submitted = _open_real_cli_review(tmp_path, monkeypatch, wt_paths)

    assert reviewer.active
    # Unreviewed local range must reject Enter and P without advancing or closing.
    reviewer.handle_key(ecodes.KEY_ENTER)
    reviewer.handle_key(ecodes.KEY_P)
    assert reviewer.active and not submitted

    if worktree_count == 3:
        assert reviewer.workspace.root == wt_paths[0]
        reviewer.handle_key(ecodes.KEY_RIGHT)
        assert reviewer.active and reviewer.workspace.root == wt_paths[1]
        reviewer.handle_key(ecodes.KEY_RIGHT)
        assert reviewer.active and reviewer.workspace.root == wt_mode

    # Final worktree is the +0 -0 mode-only change (line 0/0).
    assert "+0 -0" in overlay.last_text() and "line 0/0" in overlay.last_text()
    reviewer.handle_key(ecodes.KEY_RIGHT)
    assert reviewer.active and reviewer.confirm_accept
    text = overlay.last_text()
    assert "0/1 files left" in text and "Total left · 0 commits" in text
    assert "→ or Enter close" in text
    # P still never pushes a review-only range.
    reviewer.handle_key(ecodes.KEY_P)
    assert reviewer.active and not submitted
    # Right or Enter on 0/0 left closes cleanly without looping.
    reviewer.handle_key(finish_key)
    assert not reviewer.active and not submitted

    if worktree_count == 3:
        # Reopening after all worktrees were reviewed starts at 1/3 and closes immediately on finish_key.
        reopened, reopened_overlay, _, _ = _open_real_cli_review(
            tmp_path, monkeypatch, wt_paths, state_store=store,
        )
        assert reopened.active
        assert reopened.workspace.root == wt_paths[0]
        assert "Total left · 0 commits" in reopened_overlay.last_text()
        reopened.handle_key(finish_key)
        assert not reopened.active
    print(None)


@pytest.mark.parametrize("second_local_reviewed", [True, False])
def test_submitting_last_pushable_patch_respects_local_range_review_state(
    tmp_path, monkeypatch, second_local_reviewed,
):
    """Close after the last pushable patch when remaining local ranges are already reviewed, else open the unreviewed one.

    Parameters: tmp_path - isolated repo root; monkeypatch - snapshot isolation;
        second_local_reviewed - whether the trailing local range was already reviewed before submitting.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} second_local_reviewed={second_local_reviewed}")
    primary, remote = tmp_path / "primary", tmp_path / "remote"
    _init_repo(primary)
    remote.mkdir()
    _git(remote, "init", "--bare", "-b", "main")
    _git(primary, "remote", "add", "origin", str(remote))
    _git(primary, "push", "-u", "origin", "main")

    local_repo = tmp_path / "codex"
    _init_repo(local_repo)
    wt_local_first = tmp_path / "wt-local-first"
    wt_push = tmp_path / "wt-push"
    wt_local_last = tmp_path / "wt-local-last"
    _add_local_worktree(local_repo, wt_local_first, "chore/first", filename="a.txt", text="first\n")
    _add_local_worktree(primary, wt_push, "feat/push", filename="b.txt", text="push\n")
    last_base, last_head = _add_local_worktree(local_repo, wt_local_last, "chore/last", mode_only=True)

    store = ReviewStateStore(tmp_path / "state" / "code-review.json")
    if second_local_reviewed:
        store.save(ReviewPosition(
            session_token="old", worktree_path=str(wt_local_last), file_path="script.sh",
            line_index=0, reviewed_files=("script.sh",), mode="push", branch="chore/last",
            snapshot=f"{last_base}:{last_head}", review_base=last_base,
        ))

    reviewer, _, _, submitted = _open_real_cli_review(
        tmp_path, monkeypatch, (wt_local_first, wt_push, wt_local_last), state_store=store,
    )
    assert reviewer.workspace.root == wt_local_first
    # Check wt_local_first -> advances to wt_push.
    reviewer.handle_key(ecodes.KEY_RIGHT)
    assert reviewer.workspace.root == wt_push
    # Check wt_push and submit with Enter.
    reviewer.handle_key(ecodes.KEY_RIGHT)
    reviewer.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["feat/push"]
    if second_local_reviewed:
        assert not reviewer.active
    else:
        assert reviewer.active and reviewer.workspace.root == wt_local_last
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert not reviewer.active
    print(None)


def test_git_approved_published_worktree_counts_as_reviewed_in_f3(deliveries, tmp_path, monkeypatch):
    """Mark published worktrees with a Git review approval as already reviewed in F3.

    Parameters: deliveries - isolated origin and merged linked worktrees;
        tmp_path - isolated state root; monkeypatch - ACC snapshot isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} monkeypatch={monkeypatch}")
    primary, _remote, earlier, later, _base, first_merge, _second_merge = deliveries
    earlier_cand, later_cand = build_session_review_candidates(
        (earlier, later), runner=subprocess.run, exact_checkout=True,
    )
    assert record_default_review(earlier_cand, runner=subprocess.run)
    _git(primary, "push", "origin", f"{first_merge}:refs/heads/master")

    reviewer, overlay, _, _ = _open_real_cli_review(tmp_path, monkeypatch, (earlier, later))
    assert reviewer.active
    # earlier is already approved & published -> F3 starts on pending later, with earlier checked in sidebar.
    assert reviewer.workspace.root == later
    assert all("✓" in cell for cell in _group_cells(overlay, earlier.name))
    assert f"Total left · {later_cand.count} commits" in overlay.last_text()
    assert f"Total left · {later_cand.count + 1} commits" not in overlay.last_text()

    # Switching back to earlier shows it as already reviewed without offering publication.
    reviewer.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert reviewer.workspace.root == earlier
    assert reviewer.confirm_accept
    assert "review only" in overlay.last_text()
    assert "confirm publication" not in overlay.last_text()
    reviewer.close()
    print(None)


def test_reviewed_local_range_clears_session_review_stats(tmp_path, monkeypatch):
    """Drop fully reviewed local ranges from session_review_stats.json and reopen on new commits.

    Parameters: tmp_path - isolated state and repository root; monkeypatch - isolated XDG/ACC dirs.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import json
    from types import SimpleNamespace
    from src.code_review.resume import ReviewStateStore
    from src.notes import review_prepare
    from src.notes.review_prepare import ReviewPreparer

    state = tmp_path / "acc-state"
    xdg_state = tmp_path / "xdg-state"
    state.mkdir()
    monkeypatch.setenv("ACC_TRACKER_STATE_DIR", str(state))
    monkeypatch.setenv("XDG_STATE_HOME", str(xdg_state))

    primary = tmp_path / "local-repo"
    primary.mkdir()
    _git(primary, "init", "-q", "-b", "main")
    _git(primary, "config", "user.name", "Test")
    _git(primary, "config", "user.email", "test@example.com")
    (primary / "base.txt").write_text("base\n", encoding="utf-8")
    _git(primary, "add", "base.txt")
    _git(primary, "commit", "-q", "-m", "base")

    linked_a = tmp_path / "wt-a"
    linked_b = tmp_path / "wt-b"
    _git(primary, "worktree", "add", "-q", "-b", "fix/a", str(linked_a))
    base_a = _git(linked_a, "rev-parse", "HEAD")
    (linked_a / "a.txt").write_text("one\ntwo\n", encoding="utf-8")
    _git(linked_a, "add", "a.txt")
    _git(linked_a, "commit", "-q", "-m", "add a")
    head_a = _git(linked_a, "rev-parse", "HEAD")

    _git(primary, "worktree", "add", "-q", "-b", "fix/b", str(linked_b))
    base_b = _git(linked_b, "rev-parse", "HEAD")
    (linked_b / "b.txt").write_text("three\n", encoding="utf-8")
    _git(linked_b, "add", "b.txt")
    _git(linked_b, "commit", "-q", "-m", "add b")
    head_b = _git(linked_b, "rev-parse", "HEAD")

    row = {"tmux_name": "acc-local", "review_worktrees": [str(linked_a), str(linked_b)]}
    monkeypatch.setattr(review_prepare, "live_published_sessions", lambda: (row,))
    service = ReviewPreparer(SimpleNamespace(panel=None))
    target = state / "session_review_stats.json"

    service.prepare()
    assert json.loads(target.read_text())["acc-local"] == {
        "paths": [str(linked_a), str(linked_b)], "commits": 2, "additions": 3, "deletions": 0,
    }

    store = ReviewStateStore()
    store.save(ReviewPosition(
        session_token="push", worktree_path=str(linked_a), file_path="a.txt", line_index=0,
        reviewed_files=("a.txt",), mode="push", branch="fix/a",
        snapshot=f"{base_a}:{head_a}", review_base=base_a,
    ))
    store.save(ReviewPosition(
        session_token="push", worktree_path=str(linked_b), file_path="b.txt", line_index=0,
        reviewed_files=("b.txt",), mode="push", branch="fix/b",
        snapshot=f"{base_b}:{head_b}", review_base=base_b,
    ))

    # Same Git state, updated code-review.json -> preparer must refresh totals to zero.
    service.prepare()
    assert json.loads(target.read_text())["acc-local"] == {
        "paths": [str(linked_a), str(linked_b)], "commits": 0, "additions": 0, "deletions": 0,
    }

    # A new commit invalidates the saved snapshot and restores pending review totals.
    (linked_a / "a.txt").write_text("one\ntwo\nfour\n", encoding="utf-8")
    _git(linked_a, "commit", "-q", "-am", "more")
    service.prepare()
    assert json.loads(target.read_text())["acc-local"] == {
        "paths": [str(linked_a), str(linked_b)], "commits": 2, "additions": 3, "deletions": 0,
    }
    print(None)
