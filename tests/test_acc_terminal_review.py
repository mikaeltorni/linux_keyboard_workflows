"""Public ACC frame requests for committed changes in the purple reviewer."""

from types import SimpleNamespace
from unittest.mock import Mock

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
    assert open_review.call_args.args == (candidates[2],)
    open_review.call_args.kwargs["on_push"](candidates[2])
    assert [call.args[0] for call in controller._push_acc_reviewed_candidate.call_args_list] == [
        candidates[0], candidates[2],
    ]
    assert open_review.call_count == 2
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
    controller.review_controller.open_for_title.assert_called_once_with("acc-selected", tmux_name="acc-selected")
    controller.review_controller.open_for_unpushed_project.assert_not_called()
    print(None)
