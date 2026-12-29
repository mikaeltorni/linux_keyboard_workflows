"""Ctrl+Enter skips one CLI session of the taskbar's review batch."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from evdev import ecodes
import pytest

from src.code_review.models import LocalRange
from src.code_review.progress import Totals
from src.code_review.session_review import SessionPatch
from src.hotkey import notes_mode_push as push_module
from src.hotkey.notes_help import HELP_SECTIONS
from src.hotkey.notes_mode_push import NotesPushMixin
from src.notes.job_panel import JobPanel
from src.notes.job_queue import JobQueue
from src.notes.project_unpushed import UnpushedPushCandidate
from tests.test_code_review_controller import _controller
from tests.test_default_branch_review_support import deliveries  # noqa: F401
from tests.test_event_router_notes_support import _router
from tests.test_skip_queued_reviews import _press, _press_skip_all, batch  # noqa: F401


def _skip(batch, enter=ecodes.KEY_ENTER):
    """Press the session skip chord.

    Parameters: batch - open taskbar batch; enter - Enter variant.
    Returns: None.
    """
    print(f"batch={batch} enter={enter}")
    _press(batch.router, ecodes.KEY_LEFTCTRL, enter)
    print(None)


def _add_patch(batch):
    """Give the visible session a second patch.

    Parameters: batch - open taskbar batch.
    Returns: the first and second candidates.
    """
    print(f"batch={batch}")
    first = batch.reviewer._push_candidate
    second = replace(first, identity="extra", project_name="Extra", review_head="extra", delivery_head="extra")
    batch.reviewer._session_plan.patches.append(SessionPatch(second, Totals(), ()))
    print((first, second))
    return first, second


@pytest.mark.parametrize("enter", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
def test_each_press_skips_one_session_and_opens_the_next(batch, enter):
    """Advance without a confirmation and close after the last session.

    Parameters: batch - open taskbar batch; enter - Enter variant.
    Returns: None.
    """
    print(f"batch={batch} enter={enter}")
    first = batch.reviewer._push_candidate
    assert "Ctrl+Enter skip this session" in batch.reviewer.overlay.last_text()
    _skip(batch, enter)
    assert [call.args[0] for call in batch.save.call_args_list] == [first]
    assert batch.save.call_args.kwargs["publish"] is False
    assert batch.reviewer.active
    assert batch.reviewer._push_candidate != first
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    _skip(batch, enter)
    assert batch.save.call_count == 2
    assert not batch.reviewer.active
    assert len(batch.workers) == 1
    batch.workers.pop()()
    assert batch.publish.call_count == 2
    print(None)


def test_every_patch_of_the_session_is_skipped_together(batch):
    """Request both patches of one session with a single press.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    first, second = _add_patch(batch)
    _skip(batch)
    assert [call.args[0] for call in batch.save.call_args_list] == [first, second]
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    _press_skip_all(batch.router)
    assert "request pushes for 1 repository" in batch.reviewer.overlay.last_text()
    print(None)


def test_failed_save_keeps_only_the_failed_patch_for_retry(batch):
    """Stay on the session, name the failure and retry without duplicates.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    first, second = _add_patch(batch)
    batch.save.side_effect = [None, RuntimeError("offline")]
    _skip(batch)
    text = batch.reviewer.overlay.last_text()
    assert "Queued review 1/2" in text and "Extra: offline" in text
    assert batch.reviewer._push_candidate == second
    batch.save.reset_mock(side_effect=True)
    _skip(batch)
    assert [call.args[0] for call in batch.save.call_args_list] == [second]
    assert "Queued review 2/2" in batch.reviewer.overlay.last_text()
    print(None)


def test_skip_works_while_loading_and_ignores_repeats(batch):
    """Queue one save for a loading review, however often the chord is pressed.

    Parameters: batch - open taskbar batch.
    Returns: None.
    """
    print(f"batch={batch}")
    reviewer, queued = batch.reviewer, []
    reviewer.loading = True
    reviewer._submit = lambda work, name="": queued.append((name, work))
    _skip(batch)
    _skip(batch)
    skips = [work for name, work in queued if name == "review-skip-session"]
    assert len(skips) == 1
    batch.save.assert_not_called()
    skips[0]()
    assert batch.save.call_count == 1
    assert reviewer._batch_position == (2, 2)
    print(None)


def _open_cli_session(tmp_path, monkeypatch, *, candidates, local_ranges=()):
    """Open an F3 / badge CLI session review behind the real key router without closing the terminal.

    Parameters: tmp_path - isolated state root; monkeypatch - Git/ACC boundary replacement;
        candidates - pushable candidates for the session; local_ranges - review-only LocalRange entries.
    Returns: namespace with router, reviewer, save, publish, panel, direct_pushes, workers and notes.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} candidates={len(candidates)} local_ranges={len(local_ranges)}")
    for name in ("XDG_STATE_HOME", "ACC_TRACKER_STATE_DIR", "KBW_NOTES_FILE"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    paths = [item.repo_path for item in (*local_ranges, *candidates)]
    local_by_path = {item.repo_path: item for item in local_ranges}
    monkeypatch.setattr(push_module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-cli", "note_id": "cli-note", "review_worktrees": paths}],
    })
    monkeypatch.setattr(push_module, "snapshot_is_fresh", lambda _: True)
    monkeypatch.setattr(push_module, "build_session_review_candidates", lambda *args, **kwargs: tuple(candidates))
    monkeypatch.setattr(push_module, "local_range", lambda path: local_by_path.get(path))
    monkeypatch.setattr(push_module, "patch_inventory", lambda item, runner: (Totals(1, 1, 0), ("a.py",), ()))
    save, publish = Mock(), Mock(return_value="Pushed")
    monkeypatch.setattr(push_module, "request_review_push", save)
    monkeypatch.setattr(push_module, "advance_saved_submission", publish)
    panel = JobPanel(None, JobQueue())
    panel.sync_review_push = Mock()
    reviewer, _overlay, _state, _repo, _cursor, completed = _controller(tmp_path)
    reviewer.repository.load_unpushed_workspace = Mock(return_value=reviewer.repository.workspace)
    workers, direct_pushes = [], []
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = reviewer
    notes.job_coordinator = SimpleNamespace(panel=panel)
    notes._unpushed_push_runner = Mock()
    notes._unpushed_push_thread_runner = workers.append
    notes._acc_candidate_is_vibe = lambda _: False
    notes._notify_unpushed_push = Mock()
    real_push = notes._push_acc_reviewed_candidate

    def record_push(candidate):
        """Record direct branch pushes and forward to the default handler only when needed.

        Parameters: candidate - submitted non-delivery branch candidate.
        Returns: None.
        """
        print(f"candidate={candidate.repo_path}")
        direct_pushes.append(candidate)
        print(None)

    if any(not getattr(item, "delivery_repo", "") for item in candidates):
        notes._push_acc_reviewed_candidate = record_push
    else:
        notes._push_acc_reviewed_candidate = real_push
    router = _router(tmp_path, notes=["a"])[0]
    router._review = reviewer
    notes.open_acc_session_review("cli-note")
    workers.pop()()
    result = SimpleNamespace(
        router=router, reviewer=reviewer, save=save, publish=publish, panel=panel,
        direct_pushes=direct_pushes, workers=workers, notes=notes, completed=completed,
    )
    print(result)
    return result


@pytest.mark.parametrize("enter", [ecodes.KEY_ENTER, ecodes.KEY_KPENTER])
def test_cli_review_ctrl_enter_skips_mixed_delivery_and_review_only_session(tmp_path, monkeypatch, enter):
    """Skip a mixed CLI review while viewing a review-only worktree without closing the terminal.

    Parameters: tmp_path - isolated state root; monkeypatch - boundary stubs; enter - Enter key variant.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} enter={enter}")
    local = LocalRange(
        repo_path="/worktrees/codex-fix", project_name="codex", branch_name="fix/codex",
        review_base="base", review_head="head", count=1,
    )
    deliveries = (
        UnpushedPushCandidate(
            identity="mt_stack", commits=(), visibility="unknown", repo_path="/worktrees/mt-a",
            delivery_repo="/repos/mt_stack", project_name="mt_stack", branch_name="docs/a",
            count=1, delivery_head="head-a", review_head="head-a",
        ),
        UnpushedPushCandidate(
            identity="acc", commits=(), visibility="unknown", repo_path="/worktrees/acc-b",
            delivery_repo="/repos/acc", project_name="acc", branch_name="fix/b",
            count=1, delivery_head="head-b", review_head="head-b",
        ),
    )
    session = _open_cli_session(tmp_path, monkeypatch, candidates=deliveries, local_ranges=(local,))
    text = session.reviewer.overlay.last_text()
    assert "review only" in text
    assert "Ctrl+Enter skip this session" in text
    assert "Ctrl+Left Alt+Enter" not in text
    _press_skip_all(session.router, enter)
    assert "(1/2)" not in session.reviewer.overlay.last_text()
    session.save.assert_not_called()
    _skip(session, enter)
    assert [call.args[0] for call in session.save.call_args_list] == list(deliveries)
    assert all(call.kwargs["publish"] is False for call in session.save.call_args_list)
    assert not session.reviewer.active
    assert session.completed == []
    assert len(session.workers) == 1
    session.workers.pop()()
    assert [call.args[0] for call in session.publish.call_args_list] == list(deliveries)
    assert [call.args[0] for call in session.panel.sync_review_push.call_args_list] == [
        "/repos/mt_stack", "/repos/acc",
    ]
    print(None)


def test_cli_review_ctrl_enter_skips_review_only_session_without_pushes(tmp_path, monkeypatch):
    """Close a review-only CLI session on Ctrl+Enter without requesting any push.

    Parameters: tmp_path - isolated state root; monkeypatch - boundary stubs.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    locals_only = (
        LocalRange("/worktrees/codex-1", "codex", "fix/one", "b1", "h1", 1),
        LocalRange("/worktrees/codex-2", "codex", "fix/two", "b2", "h2", 1),
    )
    session = _open_cli_session(tmp_path, monkeypatch, candidates=(), local_ranges=locals_only)
    assert "Ctrl+Enter skip this session" in session.reviewer.overlay.last_text()
    _skip(session)
    assert not session.reviewer.active
    session.save.assert_not_called()
    session.publish.assert_not_called()
    assert session.completed == []
    print(None)


def test_cli_review_ctrl_enter_submits_direct_branch_candidates(tmp_path, monkeypatch):
    """Submit non-delivery branch pushes sequentially when skipping a non-stack CLI session.

    Parameters: tmp_path - isolated state root; monkeypatch - boundary stubs.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    branches = (
        UnpushedPushCandidate(
            identity="alpha", commits=(), visibility="unknown", repo_path="/worktrees/alpha",
            delivery_repo="", project_name="alpha", branch_name="feat/alpha",
            count=1, delivery_head="", review_head="ha",
        ),
        UnpushedPushCandidate(
            identity="beta", commits=(), visibility="unknown", repo_path="/worktrees/beta",
            delivery_repo="", project_name="beta", branch_name="feat/beta",
            count=1, delivery_head="", review_head="hb",
        ),
    )
    session = _open_cli_session(tmp_path, monkeypatch, candidates=branches)
    _skip(session)
    assert not session.reviewer.active
    session.save.assert_not_called()
    assert len(session.workers) == 1
    session.workers.pop()()
    assert session.direct_pushes == list(branches)
    print(None)


def test_cli_review_ctrl_enter_keeps_failed_patch_and_clears_state_on_close(tmp_path, monkeypatch):
    """Keep failed saves for retry, work while loading, and isolate subsequent single reviews.

    Parameters: tmp_path - isolated state root; monkeypatch - boundary stubs.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    deliveries = (
        UnpushedPushCandidate(
            identity="one", commits=(), visibility="unknown", repo_path="/worktrees/one",
            delivery_repo="/repos/one", project_name="One", branch_name="feat/one",
            count=1, delivery_head="h1", review_head="h1",
        ),
        UnpushedPushCandidate(
            identity="two", commits=(), visibility="unknown", repo_path="/worktrees/two",
            delivery_repo="/repos/two", project_name="Two", branch_name="feat/two",
            count=1, delivery_head="h2", review_head="h2",
        ),
    )
    session = _open_cli_session(tmp_path, monkeypatch, candidates=deliveries)
    session.save.side_effect = [None, RuntimeError("offline")]
    _skip(session)
    text = session.reviewer.overlay.last_text()
    assert session.reviewer.active
    assert "Could not skip:" in text and "Two: offline" in text
    assert session.reviewer._push_candidate == deliveries[1]
    session.save.reset_mock(side_effect=True)
    queued = []
    original_submit = session.reviewer._submit
    session.reviewer.loading = True
    session.reviewer._submit = lambda work, name="": queued.append((name, work))
    _skip(session)
    _skip(session)
    skips = [work for name, work in queued if name == "review-skip-session"]
    assert len(skips) == 1
    skips[0]()
    assert [call.args[0] for call in session.save.call_args_list] == [deliveries[1]]
    assert not session.reviewer.active

    # Opening an ordinary single push review afterwards must not inherit CLI session skip.
    session.reviewer._submit = original_submit
    single_push = Mock()
    session.reviewer.open_for_unpushed_project(
        deliveries[0], on_push=single_push, on_reviewed=Mock(), on_close=Mock(),
    )
    assert "Single review · One" in session.reviewer.overlay.last_text()
    assert "Ctrl+Enter skip this session" not in session.reviewer.overlay.last_text()
    _skip(session)
    assert session.reviewer.active
    single_push.assert_not_called()
    print(None)


def test_cli_session_skip_is_documented_in_f1_help():
    """Confirm the F1 help catalog documents Ctrl+Enter for both F3/CLI and queue session skips.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    entries = [entry for section in HELP_SECTIONS for entry in section.entries]
    assert any(
        "Ctrl+Enter" in entry.keys and "F3" in entry.keys and "queue" in entry.keys
        for entry in entries
    )
    print(None)


def test_cli_review_ctrl_enter_real_git_approves_and_publishes(deliveries, tmp_path, monkeypatch):
    """Approve and push a real Git delivery while skipping a review-only checkout on Ctrl+Enter.

    Parameters: deliveries - isolated origin and merged worktrees; tmp_path - isolated state;
        monkeypatch - ACC status isolation.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from tests.test_acc_terminal_review import _git

    for name in ("XDG_STATE_HOME", "ACC_TRACKER_STATE_DIR", "KBW_NOTES_FILE"):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    primary, remote, earlier, later, base, _first, second = deliveries
    local_only = tmp_path / "local-only"
    local_only.mkdir()
    _git(local_only, "init", "-b", "main")
    _git(local_only, "config", "user.name", "Test")
    _git(local_only, "config", "user.email", "test@example.com")
    _git(local_only, "commit", "--allow-empty", "-m", "base")
    local_wt = tmp_path / "local-wt"
    _git(local_only, "worktree", "add", "-b", "fix/local", str(local_wt))
    (local_wt / "note.txt").write_text("local only\n")
    _git(local_wt, "add", "note.txt")
    _git(local_wt, "commit", "-m", "local change")

    monkeypatch.setattr(push_module, "read_published_snapshot", lambda: {
        "entries": [{
            "tmux_name": "acc-real", "note_id": "real-note",
            "project_path": str(primary),
            "review_worktrees": [str(local_wt), str(earlier), str(later)],
        }],
    })
    monkeypatch.setattr(push_module, "snapshot_is_fresh", lambda _: True)
    reviewer, _overlay, _state, _repo, _cursor, completed = _controller(primary)
    reviewer.repository = GitReviewRepository()
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = reviewer
    notes.job_coordinator = None
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._acc_candidate_is_vibe = lambda _: False
    notes._notify_unpushed_push = Mock()
    router = _router(tmp_path, notes=["a"])[0]
    router._review = reviewer

    notes.open_acc_session_review("real-note")
    assert reviewer.active
    assert "review only" in reviewer.overlay.last_text()
    assert "Ctrl+Enter skip this session" in reviewer.overlay.last_text()
    assert _git(remote, "rev-parse", "refs/heads/master") == base

    _press(router, ecodes.KEY_LEFTCTRL, ecodes.KEY_ENTER)
    assert not reviewer.active
    assert completed == []
    assert _git(remote, "rev-parse", "refs/heads/master") == second
    assert _git(primary, "for-each-ref", "refs/acc/review/") != ""
    print(None)
