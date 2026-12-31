"""Public ACC frame requests for committed changes in the purple reviewer."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.hotkey.notes_mode_push import NotesPushMixin


def test_acc_review_opens_committed_checkout(monkeypatch):
    """Open the registered frame's outgoing commits without completing its note.

    Parameters: monkeypatch - pytest isolation for ACC and Git reads.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module

    checkout = "/tmp/review-project"
    candidate = SimpleNamespace(repo_path=checkout, project_name="review-project")
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-current", "project_path": checkout, "review_worktrees": [checkout]},
                    {"tmux_name": "acc-other", "project_path": "/tmp/unrelated"}],
    }, raising=False)
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda snapshot: True, raising=False)
    build_plan = Mock(return_value=(candidate,))
    monkeypatch.setattr(module, "build_session_review_candidates", build_plan)
    controller = NotesPushMixin()
    controller.active = False
    controller.review_controller = Mock(active=False)
    controller._unpushed_push_thread_runner = lambda work: work()
    controller._unpushed_push_runner = Mock()
    controller._acc_candidate_is_vibe = Mock(return_value=False)
    controller.logger = Mock()
    controller._notify_unpushed_push = Mock()
    controller.open_acc_session_review("acc-current")
    assert build_plan.call_args.args[0] == (checkout,)
    assert controller.review_controller.open_for_unpushed_project.call_args.args == (candidate,)
    controller.open_acc_session_review("acc-unknown")
    assert build_plan.call_count == 1
    print(None)


def test_acc_review_walks_non_vibe_repositories(monkeypatch):
    """Walk two eligible diffs and queue only the explicitly accepted targets.

    Parameters: monkeypatch - pytest isolation for ACC and Git reads.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module

    paths = ("/tmp/task-a", "/tmp/task-vibe", "/tmp/task-b")
    candidates = tuple(SimpleNamespace(repo_path=path) for path in paths)
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-current", "project_path": "/tmp/launch",
                     "review_worktrees": list(paths)}],
    })
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda snapshot: True)
    build_plan = Mock(return_value=candidates)
    monkeypatch.setattr(module, "build_session_review_candidates", build_plan, raising=False)
    controller = NotesPushMixin()
    controller.active = False
    controller.review_controller = Mock(active=False)
    controller._unpushed_push_thread_runner = lambda work: work()
    controller._unpushed_push_runner = Mock()
    controller._acc_candidate_is_vibe = lambda item: item is candidates[1]
    controller._push_acc_reviewed_candidate = Mock()
    controller.logger = Mock()
    open_review = controller.review_controller.open_for_unpushed_project
    controller.open_acc_session_review("acc-current")
    assert build_plan.call_args.args[0] == tuple(paths)
    assert open_review.call_args.args == (candidates[0],)
    controller._push_acc_reviewed_candidate.assert_not_called()
    open_review.call_args.kwargs["on_push"](candidates[0])
    assert [patch.candidate for patch in open_review.call_args.kwargs["session_plan"].patches] == [candidates[0], candidates[2]]
    open_review.call_args.kwargs["on_push"](candidates[2])
    assert [call.args[0] for call in controller._push_acc_reviewed_candidate.call_args_list] == [
        candidates[0], candidates[2],
    ]
    assert open_review.call_count == 1
    print(None)


def _git(path, *args):
    """Run Git against an isolated test checkout.

    Parameters: path - checkout; args - Git command arguments.
    Returns: captured Git output without trailing whitespace.
    """
    print(f"path={path} args={args}")
    import subprocess

    result = subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()
    print(result)
    return result


def test_review_pins_commit_and_pushes_from_open_linked_checkout(tmp_path):
    """Publish an accepted target and reject updates made after review.

    Parameters: tmp_path - isolated repository and local bare remote.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.code_review.repository import GitReviewRepository
    from src.notes.project_unpushed import build_session_review_candidates, push_session_review_candidate

    source, remote, linked = (tmp_path / name for name in ("source", "remote", "task"))
    source.mkdir()
    remote.mkdir()
    _git(source, "init", "-b", "main")
    _git(remote, "init", "--bare", "-b", "main")
    _git(source, "config", "user.name", "Test")
    _git(source, "config", "user.email", "test@example.com")
    _git(source, "commit", "--allow-empty", "-m", "base")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-u", "origin", "main")
    _git(source, "worktree", "add", "-b", "task", str(linked))
    (linked / "review.txt").write_text("first reviewed change\n")
    _git(linked, "add", "review.txt")
    _git(linked, "commit", "-m", "add review file")

    candidate, = build_session_review_candidates((linked, source))
    assert (candidate.repo_path, candidate.branch_name) == (str(linked), "task")
    workspace = GitReviewRepository().load_unpushed_workspace(
        candidate.repo_path, branch=candidate.branch_name,
        base_ref=candidate.review_base, head_ref=candidate.review_head,
    )
    assert [file.path for file in workspace.files] == ["review.txt"]
    assert push_session_review_candidate(candidate) == [(candidate.push_key, True, "ok")]
    assert _git(remote, "rev-parse", "refs/heads/task") == candidate.review_head
    assert _git(linked, "branch", "--show-current") == "task"
    assert build_session_review_candidates((linked, source)) == ()

    _git(linked, "commit", "--allow-empty", "-m", "another change")
    next_candidate, = build_session_review_candidates((linked,))
    _git(linked, "commit", "--allow-empty", "-m", "unreviewed change")
    result, = push_session_review_candidate(next_candidate)
    assert result[1:] == (False, "The branch changed. Open REVIEW again before pushing.")
    assert _git(remote, "rev-parse", "refs/heads/task") == candidate.review_head

    _git(source, "merge", "--no-ff", "task")
    delivered, = build_session_review_candidates((linked, source))
    assert (delivered.repo_path, delivered.branch_name) == (str(source), "main")

    second = tmp_path / "second"
    _git(source, "worktree", "add", "-b", "second", str(second))
    (second / "second.txt").write_text("only the second task changed this file\n")
    _git(second, "add", "second.txt")
    _git(second, "commit", "-m", "add second task file")
    assert build_session_review_candidates((second,), exact_checkout=True) == ()

    _git(source, "push", "origin", "main")
    isolated, = build_session_review_candidates((second,), exact_checkout=True)
    workspace = GitReviewRepository().load_unpushed_workspace(
        isolated.repo_path, branch=isolated.branch_name,
        base_ref=isolated.review_base, head_ref=isolated.review_head,
    )
    assert [file.path for file in workspace.files] == ["second.txt"]
    print(None)


def test_acc_review_prefers_owned_checkouts_over_current_worktree(monkeypatch):
    """Use all recorded edited worktrees and ignore the current checkout hint.

    Parameters: monkeypatch - pytest isolation for ACC and Git reads.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module

    checkout = "/tmp/review-current"
    candidate = SimpleNamespace(repo_path=checkout, delivery_repo="/tmp/launch")
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-current", "project_path": "/tmp/launch",
                     "worktree_path": "/tmp/read-only", "review_worktrees": [checkout, "/tmp/second-repo"]}],
    })
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda _: True)
    build_plan = Mock(return_value=(candidate,))
    monkeypatch.setattr(module, "build_session_review_candidates", build_plan)
    controller = NotesPushMixin()
    controller.active = False
    controller.review_controller = Mock(active=False)
    controller._unpushed_push_thread_runner = lambda work: work()
    controller._unpushed_push_runner = Mock()
    controller._acc_candidate_is_vibe = Mock(return_value=True)
    controller.open_acc_session_review("acc-current")
    assert build_plan.call_args.args[0] == (checkout, "/tmp/second-repo")
    assert controller.review_controller.open_for_unpushed_project.call_args.args == (candidate,)
    print(None)


def test_acc_review_ignores_launch_checkout_without_recorded_edits(monkeypatch):
    """Treat an empty edit list as having no Git review target.

    Parameters: monkeypatch - isolate ACC snapshot and Git reads.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module

    monkeypatch.setattr(module, "read_published_snapshot", lambda: {
        "entries": [{"tmux_name": "acc-idle", "project_path": "/tmp/shared",
                     "worktree_path": "/tmp/other-agent", "review_worktrees": []}],
    })
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda _: True)
    build_plan = Mock(return_value=())
    monkeypatch.setattr(module, "build_session_review_candidates", build_plan)
    controller = NotesPushMixin()
    controller.active = False
    controller.review_controller = Mock(active=False)
    controller._unpushed_push_thread_runner = lambda work: work()
    controller._unpushed_push_runner = Mock()
    controller._notify_unpushed_push = Mock()
    controller.open_acc_session_review("acc-idle")
    build_plan.assert_not_called()
    controller.review_controller.open_for_unpushed_project.assert_not_called()
    print(None)


def test_badge_without_branch_destination_opens_exact_task(monkeypatch):
    """Keep the task diff accessible from a cross-repository review badge.

    Parameters: monkeypatch - isolate ACC and Git reads.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    from src.hotkey import notes_mode_push as module

    row = {"tmux_name": "acc-selected", "note_id": "selected", "worktree_unpushed": None,
           "project_path": "/tmp/hub", "review_worktrees": ["/tmp/linked-task"]}
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {"entries": [row]})
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda _: True)
    monkeypatch.setattr(module, "build_session_review_candidates", lambda *args, **kwargs: ())
    controller = NotesPushMixin()
    controller.active = False
    controller.review_controller = Mock(active=False, preparing_open=False)
    controller._unpushed_push_thread_runner = lambda work: work()
    controller._unpushed_push_runner = Mock()
    controller._notify_unpushed_push = Mock()
    controller.open_acc_session_review("selected")
    controller.review_controller.open_for_title.assert_called_once_with("acc-selected", tmux_name="acc-selected", source="badge")
    controller.review_controller.open_for_unpushed_project.assert_not_called()
    print(None)


@pytest.mark.parametrize("first", ["taskbar", "age_box"])
def test_desktop_review_reopens_with_runtime_logger(tmp_path, monkeypatch, first):
    """Render the selected task from either desktop action and allow another after Escape.

    Parameters: tmp_path - isolated task and notes directory; monkeypatch - desktop dependencies;
        first - action used before cancelling and trying the other entry point.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} first={first}")
    from evdev import ecodes

    from src.code_review.controller import CodeReviewController
    from src.code_review.models import ReviewSession
    from src.code_review.review_monitor import ReviewTarget
    from src.debug_logger import DebugLogger
    from src.hotkey import notes_mode_push
    from tests.test_code_review_controller import _Overlay, _Repository, _State, _workspace
    from tests.test_event_router_notes import _router

    target = ReviewTarget((0, 0, 3840, 2160), None, "primary", "primary")
    probe = Mock(return_value=target)
    monkeypatch.setattr("src.code_review.controller.probe_review_target", probe)
    sink = Mock()
    monkeypatch.setattr("src.debug_logger.get_logger", lambda *args, **kwargs: sink)
    selected = ReviewSession("one", "note-1", str(tmp_path), "Demo", "codex", 1, "same",
                             tmux_name="acc-selected", review_worktrees=(str(tmp_path),))
    other = ReviewSession("two", "note-2", str(tmp_path), "Demo", "codex", 2, "same",
                          tmux_name="acc-other", review_worktrees=())
    row = {"tmux_name": "acc-selected", "note_id": "note-1", "review_worktrees": [str(tmp_path)]}
    monkeypatch.setattr(notes_mode_push, "read_published_snapshot", lambda: {"entries": [row]})
    monkeypatch.setattr(notes_mode_push, "snapshot_is_fresh", lambda _: True)
    # A checkout without a branch push destination uses the shared task reviewer.
    monkeypatch.setattr(notes_mode_push, "build_session_review_candidates", lambda *args, **kwargs: ())
    overlay = _Overlay()
    completed = Mock()
    review = CodeReviewController(
        overlay=overlay, repository=_Repository(_workspace(tmp_path)), state_store=_State(),
        session_provider=lambda: [other, selected], complete_note=completed,
        logger=DebugLogger(console_output=False), submit=lambda work: work(),
    )
    router, _ = _router(tmp_path)
    router._review = router._notes.review_controller = review
    router._notes._unpushed_push_thread_runner = lambda work: work()
    actions = {
        "taskbar": lambda: router.open_acc_session_close("acc-selected"),
        "age_box": lambda: router.open_acc_session_review("note-1"),
    }
    second = "taskbar" if first == "age_box" else "age_box"
    for action in (first, second):
        actions[action]()
        assert review.active and not review.loading
        assert review.sessions == [selected]
        assert "src/a.py" in overlay.last_text()
        review.handle_key(ecodes.KEY_ESC)
        assert not review.active
        completed.assert_not_called()
        overlay.calls.clear()
        if action == first:
            assert any("monitor_source=primary" in call.args[-1] for call in sink.log.call_args_list)
            probe.side_effect = ValueError("unreadable monitor geometry")
    print(None)


@pytest.fixture
def cli_review(tmp_path, monkeypatch):
    """Open two pinned worktrees with identical file names from one ACC frame.
    Parameters: tmp_path - isolated Git root; monkeypatch - replace desktop status reads.
    Returns: reviewer, overlay and captured submissions.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    import subprocess
    from src.code_review.repository import GitReviewRepository
    from src.hotkey import notes_mode_push as module
    from tests.test_code_review_controller import _controller

    source, remote = tmp_path / "source", tmp_path / "remote"
    source.mkdir()
    remote.mkdir()
    _git(source, "init", "-b", "main")
    _git(remote, "init", "--bare", "-b", "main")
    _git(source, "config", "user.name", "Test")
    _git(source, "config", "user.email", "test@example.com")
    _git(source, "commit", "--allow-empty", "-m", "base")
    _git(source, "remote", "add", "origin", str(remote))
    _git(source, "push", "-u", "origin", "main")
    paths = []
    for name, value in (("alpha", "violet"), ("beta", "orange"), ("other", "private-peer")):
        path = tmp_path / name
        _git(source, "worktree", "add", "-b", name, str(path))
        (path / "color.txt").write_text(value + "\n")
        _git(path, "add", "color.txt")
        _git(path, "commit", "-m", f"update {name}")
        paths.append(str(path))
    monkeypatch.setattr(module, "read_published_snapshot", lambda: {"entries": [
        {"tmux_name": "acc-peer", "review_worktrees": paths[2:]},
        {"tmux_name": "acc-selected", "review_worktrees": paths[:2]},
    ]})
    monkeypatch.setattr(module, "snapshot_is_fresh", lambda _: True)
    reviewer, overlay, *_ = _controller(tmp_path)
    reviewer.repository = GitReviewRepository()
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = reviewer
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._acc_candidate_is_vibe = lambda _: False
    submitted = []
    notes._push_acc_reviewed_candidate = submitted.append
    notes.open_acc_session_review("acc-selected")
    result = reviewer, overlay, submitted
    print(result)
    return result


def test_one_cli_overlay(cli_review):
    """Advance without hiding or opening another review window.
    Parameters: cli_review - isolated terminal review.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    assert "violet" in overlay.last_text() and "orange" not in overlay.last_text()
    assert "CLI repositories · source\n" in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["alpha"]
    assert "orange" in overlay.last_text() and "violet" not in overlay.last_text()
    assert [call[0] for call in overlay.calls if call[0] in ("show", "hide")] == ["show"]
    review.handle_key(ecodes.KEY_ENTER)
    assert len(submitted) == 1
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["alpha", "beta"]
    assert not review.active
    print(None)


def test_right_arrow_advances_to_next_cli_worktree(cli_review):
    """Advance across both checked worktrees with Right, then finish the last with Enter.

    Parameters: cli_review - isolated two-worktree terminal review.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    review.handle_key(ecodes.KEY_RIGHT)
    assert not submitted
    review.handle_key(ecodes.KEY_RIGHT)
    assert [item.branch_name for item in submitted] == ["alpha"]
    assert "orange" in overlay.last_text() and "violet" not in overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    assert [item.branch_name for item in submitted] == ["alpha"]
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["alpha", "beta"]
    assert not review.active
    print(None)


def test_cli_switch_and_approve_out_of_order(cli_review, tmp_path):
    """Route both control arrows and submit only the visibly reviewed revision.
    Parameters: cli_review - two pinned diffs; tmp_path - isolated router root.
    Returns: None.
    """
    print(f"cli_review={cli_review} tmp_path={tmp_path}")
    from evdev import ecodes
    from tests.test_event_router_notes import _event, _router

    review, overlay, submitted = cli_review
    router, _ = _router(tmp_path)
    router._review = review
    review.handle_key(ecodes.KEY_RIGHT)
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    for key, expected, absent in (
        (ecodes.KEY_DOWN, "orange", "violet"),
        (ecodes.KEY_RIGHT, "violet", "orange"),
        (ecodes.KEY_RIGHT, "orange", "violet"),
        (ecodes.KEY_UP, "violet", "orange"),
        (ecodes.KEY_UP, "orange", "violet"),
    ):
        router.route(_event(key, 1))
        router.route(_event(key, 0))
        text = overlay.last_text()
        assert expected in text and absent not in text and "private-peer" not in text
        assert "Total left · 1 commit" in text
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    review.handle_key(ecodes.KEY_ENTER)
    assert submitted == []
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["beta"]
    assert "violet" in overlay.last_text() and "orange" not in overlay.last_text()
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["beta", "alpha"]
    print(None)


def test_cli_scoped_switch(tmp_path):
    """Exercise exact CLI worktrees in the completion reviewer.
    Parameters: tmp_path - temporary session directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace
    from evdev import ecodes
    from tests.test_code_review_controller import _controller, _workspace

    review, overlay, _, repo, *_ = _controller(tmp_path)
    first, second = tmp_path / "left", tmp_path / "right"
    session = replace(review.session_provider()[0], tmux_name="acc-one",
                      review_worktrees=(str(first), str(second)))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in (first, second)}
    review.open_for_title("acc-one", tmux_name="acc-one")
    for key, path in ((ecodes.KEY_DOWN, second), (ecodes.KEY_UP, first)):
        review.handle_key(key, ctrl_down=True)
        assert review.workspace.root == path
        assert str(path) in overlay.last_text()
        assert " │ " in next(row for row in overlay.last_text().splitlines() if f"▶ {path.name}" in row)
    review.handle_key(ecodes.KEY_ESC)
    print(None)


def test_cli_switch_worker_cannot_reopen_after_escape(cli_review):
    """Leave input available while the new range is loading and ignore late results.
    Parameters: cli_review - active real Git review.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    pending = []
    review.submit = pending.append
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert review.loading and len(pending) == 1
    review.handle_key(ecodes.KEY_ENTER)
    review.handle_key(ecodes.KEY_ESC)
    pending.pop()()
    assert not review.active and not submitted
    assert [call[0] for call in overlay.calls if call[0] in ("show", "hide")] == ["show", "hide"]
    print(None)


def test_cli_worktree_sidebar(cli_review):
    """Check the rendered right column stays aligned and follows the selected diff.
    Parameters: cli_review - active two-worktree overlay.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    from evdev import ecodes
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    review, overlay, _ = cli_review
    for index, name in enumerate(("alpha", "beta"), start=1):
        plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 220))
        rows = plain.splitlines()
        header = next(row for row in rows if "WORKTREES" in row)
        column = header.index("WORKTREES")
        cells = [row[column:].strip() for row in rows if row[column - 3:column] == " │ "]
        start = next(i for i, cell in enumerate(cells) if cell.startswith("WORKTREES"))
        assert f"{index}/2" in cells[start] and "Ctrl+↑/↓" in cells[start]
        assert cells[start + 1].endswith("alpha")
        assert "color.txt" in cells[start + 2]
        assert cells[start + 3].startswith("────")
        assert cells[start + 4].endswith("beta")
        assert "color.txt" in cells[start + 5]
        assert cells[start + 6].startswith("────")
        assert plain.count("color.txt") == 3  # filename header plus both groups
        for offset, seen in ((2, True), (5, index == 2)):
            row = cells[start + offset]
            assert "01 color.txt" in row and "+1 -0" in row
            assert ("1/1 ●" if seen else "0/1 ○") in row
            assert ("▶" in row) == (offset == (2 if index == 1 else 5))
        assert f"▶ {name}" in cells
        assert "private-peer" not in plain and "other" not in cells
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    print(None)


def test_long_cli_sidebar_keeps_selected_duplicate_visible(tmp_path):
    """Distinguish same-name tasks and keep the last entry and file map on screen.
    Parameters: tmp_path - isolated session directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace
    from evdev import ecodes
    from tests.test_code_review_controller import _controller, _workspace

    review, overlay, _, repo, *_ = _controller(tmp_path)
    paths = [tmp_path / f"repo-{i:03}" / "task" for i in range(120)]
    session = replace(review.session_provider()[0], tmux_name="acc-many",
                      review_worktrees=tuple(map(str, paths)))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in paths}
    review.open_for_title("acc-many", tmux_name="acc-many")
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    frame = overlay.last_text()
    assert "WORKTREES 120/120" in frame and "▶ repo-119/task" in frame
    assert "repo-118/task" in frame and "repo-000/task" not in frame
    assert "REVIEW MAP" in frame and "src/a.py" in frame
    previous = frame.split("repo-118/task", 1)[1].split("repo-119/task", 1)[0]
    assert "src/a.py" in previous and "src/b.py" in previous
    review.handle_key(ecodes.KEY_ESC)
    print(None)


def test_cli_failed_load_keeps_sidebar_and_escape_route(tmp_path):
    """Allow leaving a missing checkout without approving or closing the session.
    Parameters: tmp_path - isolated scoped worktrees.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace
    from evdev import ecodes
    from tests.test_code_review_controller import _controller, _workspace

    review, overlay, _, repo, _, completed = _controller(tmp_path)
    paths = (tmp_path / "good", tmp_path / "missing")
    session = replace(review.session_provider()[0], tmux_name="acc-load",
                      review_worktrees=tuple(map(str, paths)))
    review.session_provider = lambda: [session]
    repo.load_completion_workspace = lambda path: (
        _workspace(path) if path == paths[0] else missing()
    )

    def missing():
        """Fail every attempt to read the absent checkout.
        Parameters: none.
        Returns: never.
        """
        print("parameters=none")
        raise OSError("missing checkout")

    review.open_for_title("acc-load", tmux_name="acc-load")
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert "missing checkout" in overlay.last_text() and "▶ missing" in overlay.last_text()
    review.handle_key(ecodes.KEY_ENTER)
    assert review.workspace is None and not completed
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert review.workspace.root == paths[0] and "▶ good" in overlay.last_text()
    review.handle_key(ecodes.KEY_ESC)
    print(None)


def test_mixed_cli_includes_published_files_without_push(cli_review, tmp_path):
    """Show committed task files even if only one checkout has a push target.
    Parameters: cli_review - active isolated session; tmp_path - local Git roots.
    Returns: None.
    """
    print(f"cli_review={cli_review} tmp_path={tmp_path}")
    from evdev import ecodes
    import subprocess

    review, overlay, submitted = cli_review
    review.close()
    _git(tmp_path / "alpha", "push", "origin", "alpha")
    notes = NotesPushMixin()
    notes.active = False
    notes.review_controller = review
    notes._unpushed_push_runner = subprocess.run
    notes._unpushed_push_thread_runner = lambda work: work()
    notes._acc_candidate_is_vibe = lambda _: False
    notes._record_acc_review = Mock()
    notes._push_acc_reviewed_candidate = submitted.append
    notes.open_acc_session_review("acc-selected")
    assert "WORKTREES 1/2" in overlay.last_text()
    assert "violet" in overlay.last_text() and "review only" in overlay.last_text()
    for key in (ecodes.KEY_ENTER, ecodes.KEY_P, ecodes.KEY_RIGHT):
        review.handle_key(key)
    assert review.active and not submitted
    notes._record_acc_review.assert_not_called()
    assert "orange" in overlay.last_text() and not review.reviewed_files
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert [item.branch_name for item in submitted] == ["beta"]
    print(None)


def _group_cells(overlay, name):
    """Read one checkout's rendered header and file rows in the right column.
    Parameters: overlay - recorded review frames; name - checkout label.
    Returns: header and file cells without formatting markers.
    """
    print(f"overlay={overlay} name={name}")
    from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup

    plain, _ = notes_overlay_markup(format_notes_overlay_text(overlay.last_text(), 220))
    cells = [row.rpartition(" │ ")[2].strip() for row in plain.splitlines() if " │ " in row]
    start = next(i for i, cell in enumerate(cells) if cell.endswith(name))
    end = next(i for i in range(start, len(cells)) if cells[i].startswith("────"))
    result = cells[start:end]
    print(result)
    return result


def test_right_marks_only_selected_committed_worktree(cli_review):
    """Keep checks on the reviewed checkout when the next one has the same file.
    Parameters: cli_review - real Git review with color.txt in two worktrees.
    Returns: None.
    """
    print(f"cli_review={cli_review}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    review.handle_key(ecodes.KEY_RIGHT)
    for key in (None, ecodes.KEY_DOWN, ecodes.KEY_UP):
        if key:
            review.handle_key(key, ctrl_down=True)
        alpha = _group_cells(overlay, "alpha")
        beta = _group_cells(overlay, "beta")
        assert len(alpha) == len(beta) == 2
        assert all("✓" in cell for cell in alpha)
        assert all("✓" not in cell for cell in beta)
        assert "color.txt" in alpha[1] and "color.txt" in beta[1]
    assert not submitted
    print(None)


def test_scoped_right_traversal_and_revision_guard(tmp_path):
    """Check files in order, keep per-checkout marks and drop stale checks on reload.
    Parameters: tmp_path - isolated completion worktrees.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from dataclasses import replace
    from evdev import ecodes
    from tests.test_code_review_controller import _controller, _workspace

    review, overlay, _, repo, _, completed = _controller(tmp_path)
    left, right = tmp_path / "left", tmp_path / "right"
    session = replace(review.session_provider()[0], tmux_name="acc-files",
                      review_worktrees=(str(left), str(right)))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in (left, right)}
    review.open_for_title("acc-files", tmux_name="acc-files")
    review.handle_key(ecodes.KEY_RIGHT)
    title, first, second = _group_cells(overlay, "left")
    assert "✓" not in title and "✓" in first and "src/a.py" in first
    assert "▶" in second and "src/b.py" in second and "✓" not in second
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    inactive = _group_cells(overlay, "left")
    assert ["✓" in cell for cell in inactive] == [False, True, False]
    assert inactive[1:] == [first, second.removeprefix("▶").strip()]
    assert "01 src/a.py" in first and "+1 -1" in first and "1/1 ●" in first
    assert "02 src/b.py" in second and "1/1 ●" in second
    assert "03 src/a.py" in _group_cells(overlay, "right")[1]
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert "▶" in _group_cells(overlay, "left")[2]
    review.handle_key(ecodes.KEY_RIGHT)
    assert all("✓" in cell for cell in _group_cells(overlay, "left"))
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert all("✓" in cell for cell in _group_cells(overlay, "left"))
    assert not any("✓" in cell for cell in _group_cells(overlay, "right"))
    repo.completion_workspaces[left] = replace(_workspace(left), snapshot="changed")
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert not any("✓" in cell for cell in _group_cells(overlay, "left"))
    assert not review.confirm_accept and not completed
    print(None)


@pytest.mark.parametrize("dirty", [False, True])
def test_right_arrow_advances_to_next_completion_worktree(tmp_path, dirty):
    """Advance on the last check while keeping commits and final completion explicit.

    Parameters: tmp_path - isolated completion worktrees; dirty - whether the first checkout needs a commit.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} dirty={dirty}")
    from dataclasses import replace
    from evdev import ecodes
    from tests.test_code_review_controller import _controller, _workspace

    review, overlay, _, repo, _, completed = _controller(tmp_path)
    left, right = tmp_path / "left", tmp_path / "right"
    session = replace(review.session_provider()[0], tmux_name="acc-files",
                      review_worktrees=(str(left), str(right)))
    review.session_provider = lambda: [session]
    repo.completion_workspaces = {path: _workspace(path) for path in (left, right)}
    if not dirty:
        repo.load_workspace = lambda path: replace(_workspace(path), files=())
    review.open_for_title("acc-files", tmux_name="acc-files")
    for _ in range(2):
        review.handle_key(ecodes.KEY_RIGHT)
    assert not repo.commits
    if dirty:
        assert review.workspace.root == left and review.confirm_accept
        assert "commit" in overlay.last_text().lower()
        review.handle_key(ecodes.KEY_RIGHT)
        assert len(repo.commits) == 1
    assert review.workspace.root == right and not review.confirm_accept
    assert not completed and review.pending_completion is None
    for _ in range(2):
        review.handle_key(ecodes.KEY_RIGHT)
    assert review.workspace.root == right and review.confirm_accept
    review.handle_key(ecodes.KEY_RIGHT)
    assert review.workspace.root == right and review.confirm_accept
    assert review.pending_completion is None and not completed
    review.handle_key(ecodes.KEY_ENTER)
    assert review.pending_completion is not None and not completed
    review.handle_key(ecodes.KEY_ENTER)
    assert completed == ["note-1"]
    print(None)


def test_agent_jump_keeps_acc_frame_identity(cli_review, monkeypatch):
    """Use the F3 terminal across worktrees even without a cached monitor row.
    Parameters: cli_review - real linked worktrees; monkeypatch - desktop stubs.
    Returns: None.
    """
    print(f"{cli_review=} {monkeypatch=}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    calls = []
    monkeypatch.setattr("src.notes.workspace_runtime.resolve_tmux_kitty_platform_window_id",
                        lambda name, **kw: calls.append(name) or 37)
    monkeypatch.setattr("src.notes.workspace_monitor_placement.activate_window",
                        lambda window, **kw: calls.append(window) or True)
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert "orange" in overlay.last_text()
    review.handle_key(ecodes.KEY_A)
    assert calls == ["acc-selected", "37"]
    assert review.return_to_review() and "orange" in overlay.last_text()
    assert not submitted
    print(None)


def test_decline_current_worktree_only(cli_review, tmp_path):
    """Cancel, then decline one added file without submitting either checkout.
    Parameters: cli_review - real F3 session; tmp_path - checkout parent.
    Returns: None.
    """
    print(f"{cli_review=} {tmp_path=}")
    from evdev import ecodes

    review, overlay, submitted = cli_review
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    root = tmp_path / "beta"
    head = _git(root, "rev-parse", "HEAD")
    assert "Decline file" in overlay.last_text()
    review.handle_key(ecodes.KEY_D)
    assert "color.txt" in overlay.last_text() and "Enter" in overlay.last_text()
    review.handle_key(ecodes.KEY_ESC)
    assert review.active and _git(root, "rev-parse", "HEAD") == head
    review.request_decline()
    jobs = []
    review.submit = jobs.append
    review.handle_key(ecodes.KEY_ENTER)
    assert jobs and _git(root, "rev-parse", "HEAD") == head
    while jobs:
        jobs.pop(0)()
    assert _git(root, "rev-parse", "HEAD^") == head
    assert not (root / "color.txt").exists()
    assert _git(root, "status", "--porcelain") == ""
    assert (tmp_path / "alpha/color.txt").read_text() == "violet\n"
    assert not submitted and review.active and not review.workspace.files
    print(None)
