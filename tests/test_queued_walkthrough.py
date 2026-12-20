"""F4 walkthrough choices survive a restart and right-click queue discovery."""

from dataclasses import replace
import re

from evdev import ecodes
import pytest

from tests.test_review_reconciliation import scan
from tests.test_acc_terminal_review import _git
from tests.test_code_review_controller import _controller, _workspace
from tests.test_default_branch_review_support import deliveries


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    """Keep the live desktop's review state and tracker data outside these checks.
    Parameters: tmp_path - temporary workspace; monkeypatch - per-test environment.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("CODEX_AGENT_TRACKER_STATE_DIR", str(tmp_path / "tracker"))
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(tmp_path / "absent"))
    print(None)


def close_task(primary, paths, confirm, *, push=False):
    """Skip a scoped review through F4, then confirm or cancel.
    Parameters: primary - owning checkout; paths - recorded edited roots; confirm - accept the skip; push - request publication.
    Returns: None.
    """
    print(f"primary={primary} paths={paths} confirm={confirm} push={push}")
    controller, overlay, _, repository, _, completed = _controller(primary)
    controller.vibe_project_names = set()
    repository.completion_workspaces = {path: _workspace(path) for path in paths}
    selected = replace(controller.session_provider()[0], project_path=str(paths[0]),
                       tmux_name="acc-selected", review_worktrees=tuple(map(str, paths)))
    controller.session_provider = lambda: [selected]
    controller.open_for_title("Demo", tmux_name="acc-selected")
    if push:
        controller.skip_walkthrough()
        assert "Enter = request push" in overlay.last_text()
    else:
        controller.handle_key(ecodes.KEY_ENTER, ctrl_down=True)
        assert "nothing committed or pushed" in overlay.last_text()
    controller.handle_key(ecodes.KEY_ENTER if confirm else ecodes.KEY_ESC)
    assert completed == (["note-1"] if confirm else [])
    assert not repository.commits
    print(None)


def right_click(primary):
    """Open the taskbar queue with a new controller and the local origin.
    Parameters: primary - temporary managed checkout.
    Returns: live reviewer for the first queued card.
    """
    print(f"primary={primary}")
    notes, panel = scan(primary)
    assert str(primary) in panel.review_push_jobs
    notes.open_queued_push_review()
    reviewer = notes.review_controller
    assert reviewer.active
    print(object.__repr__(reviewer))
    return reviewer


def totals(reviewer):
    """Read the rendered queue workload without overlay color markers.
    Parameters: reviewer - visible review controller.
    Returns: remaining commit count, added lines and removed lines.
    """
    print(f"reviewer={object.__repr__(reviewer)}")
    row = reviewer.overlay.last_text().split("Total left · ")[1].splitlines()[0]
    result = tuple(map(int, re.findall(r"\d+", row)))
    print(result)
    return result


@pytest.mark.parametrize("mode", ["cancel", "first", "last", "both", "destination"])
def test_restart_counts_only_pending_deliveries(deliveries, tmp_path, mode):
    """Exclude confirmed skips from active and following deltas without approving or publishing.
    Parameters: deliveries - two worktree integrations; tmp_path - isolated state;
        mode - cancellation, selected scope or changed origin.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} mode={mode}")
    primary, remote, earlier, later, base, first, second = deliveries
    paths = {"first": (earlier,), "last": (later,)}.get(mode, (earlier, later))
    close_task(primary, paths, mode != "cancel")
    if mode == "destination":
        alternate = tmp_path / "alternate"
        _git(tmp_path, "clone", "--bare", str(remote), str(alternate))
        _git(primary, "remote", "set-url", "origin", str(alternate))
    reviewer = right_click(primary)
    if mode == "both":
        assert not reviewer.workspace.files
        assert "Walkthrough skipped" in reviewer.overlay.last_text()
    else:
        expected = "later.txt" if mode == "first" else "earlier.txt"
        assert [f.path for f in reviewer.workspace.files] == [expected]
    left = {"first": 1, "last": 1, "both": 0}.get(mode, 2)
    assert totals(reviewer) == (2 * left, left, 0)
    reviewer.handle_key(ecodes.KEY_ESC)
    assert _git(primary, "for-each-ref", "refs/acc") == ""
    assert _git(remote, "rev-parse", "master") == base
    if mode == "both":
        reviewer = right_click(primary)
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert _git(remote, "rev-parse", "master") == first
        assert "Walkthrough skipped" in reviewer.overlay.last_text()
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert _git(remote, "rev-parse", "master") == second
    print(None)


@pytest.mark.parametrize("mode", ["mixed", "both", "resolution", "approved", "alt", "alt-before"])
def test_remote_merge_preserves_only_exact_skips(deliveries, tmp_path, mode):
    """Review remaining work once after merging a remote ignore change.
    Parameters: deliveries - isolated local default and origin; tmp_path - scratch directory;
        mode - partial, complete, push-requested or modified integration.
    Returns: None.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} mode={mode}")
    primary, remote, earlier, later, *_ = deliveries
    side = tmp_path / "side"
    _git(tmp_path, "clone", str(remote), str(side))
    (side / ".gitignore").write_text("/tmp/\n")
    _git(side, "add", ".gitignore")
    _git(side, "-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-m", "ignore")
    _git(side, "push")
    if mode == "approved":
        from src.notes.default_branch_review import record_default_review
        from src.notes.project_unpushed import build_session_review_candidates

        approved, = build_session_review_candidates((earlier,))
        assert record_default_review(approved)
    if mode != "alt":
        targets = (later,) if mode in ("mixed", "approved", "alt-before") else (earlier, later)
        close_task(primary, targets, True, push=mode == "alt-before")
    _git(primary, "fetch")
    _git(primary, "merge", "--no-commit", "origin/master")
    if mode == "resolution":
        (primary / "extra").write_text("new resolution\n")
        _git(primary, "add", "extra")
    _git(primary, "commit", "-m", "join")
    joined = _git(primary, "rev-parse", "HEAD")
    if mode == "alt":
        close_task(primary, (later,), True, push=True)
    refs = _git(primary, "for-each-ref", "refs/acc")
    (primary / "new").write_text("subsequent change\n")
    _git(primary, "add", "new")
    _git(primary, "commit", "-m", "subsequent")
    reviewer = right_click(primary)
    paths, workload = {
        "both": (["new"], (1, 1, 0)),
        "approved": (["new"], (1, 1, 0)),
        "resolution": (["earlier.txt", "extra", "later.txt"], (6, 4, 0)),
    }.get(mode, (["earlier.txt"], (3, 2, 0)))
    assert [f.path for f in reviewer.workspace.files] == paths
    assert totals(reviewer) == workload
    assert _git(primary, "for-each-ref", "refs/acc") == refs
    if mode in ("both", "approved"):
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert _git(remote, "rev-parse", "master") == _git(side, "rev-parse", "HEAD")
        assert "Walkthrough skipped" in reviewer.overlay.last_text()
        assert totals(reviewer) == (0, 0, 0)
    if mode == "mixed":
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert _git(remote, "rev-parse", "master") != joined
        reviewer.handle_key(ecodes.KEY_RIGHT)
        reviewer.handle_key(ecodes.KEY_ENTER)
        assert _git(remote, "rev-parse", "master") == joined
        assert [f.path for f in reviewer.workspace.files] == ["new"]
    print(None)
