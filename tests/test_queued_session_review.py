"""One CLI's completed work stays together across queue and focused review."""

from dataclasses import replace
from unittest.mock import Mock

import pytest
from evdev import ecodes

from src.hotkey import notes_mode_push
from src.overlay.notes_display import format_notes_overlay_text, notes_overlay_markup
from tests.test_acc_terminal_review import _git
from tests.test_default_branch_review_support import deliveries
from tests.test_queued_walkthrough import private_state, totals
from tests.test_running_review_filter import _harness, _session_row, _write_snapshot


@pytest.fixture
def completed_cli(deliveries, tmp_path, private_state):
    """Merge a follow-up and another repository for one CLI beside an unrelated delivery.
    Parameters: deliveries - managed repository fixture; tmp_path - local remotes; private_state - isolated ACC state.
    Returns: reviewer harness, additional repository and task checkout.
    """
    print(f"deliveries={deliveries} tmp_path={tmp_path} private_state={private_state}")
    primary, remote, earlier, later, *_ = deliveries
    (later / "guide.txt").write_text("guide\n")
    _git(later, "add", "guide.txt")
    _git(later, "commit", "-m", "docs")
    _git(primary, "merge", "--no-ff", "later")
    other, origin, linked = (tmp_path / name for name in ("other", "origin", "linked"))
    _git(tmp_path, "clone", "--bare", str(remote), str(origin))
    _git(tmp_path, "clone", str(origin), str(other))
    _git(other, "config", "user.name", "Test")
    _git(other, "config", "user.email", "test@example.com")
    _git(other, "worktree", "add", "-b", "linked", str(linked))
    (linked / "other.txt").write_text("other\n")
    _git(linked, "add", "other.txt")
    _git(linked, "commit", "-m", "other")
    _git(other, "merge", "--no-ff", "linked")
    _write_snapshot(tmp_path / "tracker", [
        _session_row("acc-one", "", "DONE", review_worktrees=[str(linked), str(later)]),
        _session_row("acc-peer", "", "DONE", review_worktrees=[str(earlier)]),
    ])
    notes, panel, _ = _harness(primary)
    assert panel.sync_review_push(str(primary), discover=True)
    assert panel.sync_review_push(str(other), discover=True)
    print(object.__repr__(notes), other, linked)
    return notes, other, linked


@pytest.mark.parametrize("entry", ["queue", "F4"])
def test_completion_sidebar(completed_cli, deliveries, entry):
    """Keep both checkouts on the right, with one combined task diff and no peer.
    Parameters: completed_cli - session harness; deliveries - local Git roots; entry - review gesture.
    Returns: None.
    """
    print(f"completed_cli={object.__repr__(completed_cli)} deliveries={deliveries} entry={entry}")
    notes, other, linked = completed_cli
    primary, remote, earlier, later, base, *_ = deliveries
    review = notes.review_controller
    if entry == "queue":
        notes.open_queued_push_review()
    else:
        selected = replace(review.session_provider()[0], project_path=str(primary), tmux_name="acc-one",
                           review_worktrees=(str(linked), str(later)))
        review.session_provider = lambda: [selected]
        review.open_for_title("Demo", tmux_name="acc-one")
    for index, path in enumerate((linked, later), 1):
        plain, _ = notes_overlay_markup(format_notes_overlay_text(review.overlay.last_text(), 220))
        sidebar = "\n".join(line.split(" │ ", 1)[1] for line in plain.splitlines() if " │ " in line)
        assert f"CLI repositories · other, {primary.name}" in plain
        assert f"WORKTREES {index}/2" in sidebar
        assert f"▶ {path.name}" in sidebar
        assert all(name in sidebar for name in ("other.txt", "later.txt", "guide.txt"))
        assert "earlier.txt" not in plain
        for filename, coverage in (("other.txt", "1/1 ●"), ("guide.txt", "0/1 ○" if index == 1 else "1/1 ●"),
                                   ("later.txt", "0/1 ○")):
            row = next(line for line in sidebar.splitlines() if filename in line)
            assert coverage in row and "+1 -0" in row, row
        assert review.workspace.root == path
        if entry == "queue":
            assert "Queued review 1/2" in plain
            assert totals(review) == (8, 4, 0)
        if index == 1:
            review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert {file.path for file in review.workspace.files} == {"guide.txt", "later.txt"}
    review.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == base
    assert _git(other, "rev-parse", "origin/master") == base
    print(None)


def test_group_saves_before_advancing(completed_cli, deliveries, monkeypatch):
    """Retry a failed save, submit only the selected checkout, then visit the peer.
    Parameters: completed_cli - session harness; deliveries - isolated remotes; monkeypatch - inject a failed save.
    Returns: None.
    """
    print(f"completed_cli={object.__repr__(completed_cli)} deliveries={deliveries} monkeypatch={monkeypatch}")
    notes, other, linked = completed_cli
    primary, remote, earlier, later, base, *_ = deliveries
    review = notes.review_controller
    persist = notes_mode_push.request_review_push
    notes.open_queued_push_review()
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert review.workspace.root == later
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_UP, ctrl_down=True)
    assert review.workspace.root == linked and not review.reviewed_files
    review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    assert len(review.reviewed_files) == 1
    review.handle_key(ecodes.KEY_RIGHT)
    monkeypatch.setattr(notes_mode_push, "request_review_push", Mock(side_effect=RuntimeError("offline")))
    review.handle_key(ecodes.KEY_ENTER)
    assert "Could not save submission" in review.overlay.last_text()
    assert review.workspace.root == later
    monkeypatch.setattr(notes_mode_push, "request_review_push", persist)
    review.handle_key(ecodes.KEY_ENTER)
    assert review.workspace.root == linked
    assert "Queued review 1/2" in review.overlay.last_text()
    assert _git(remote, "rev-parse", "master") == base
    assert _git(other, "rev-parse", "origin/master") == base
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert _git(other, "rev-parse", "origin/master") == _git(other, "rev-parse", "HEAD")
    assert review.workspace.root == earlier
    assert "Queued review 2/2" in review.overlay.last_text()
    review.handle_key(ecodes.KEY_RIGHT)
    review.handle_key(ecodes.KEY_ENTER)
    assert not review.active
    assert _git(remote, "rev-parse", "master") == _git(primary, "rev-parse", "HEAD")
    print(None)


def test_interleaved_deliveries(completed_cli, deliveries):
    """Show separate checklists when an intervening merge belongs to another CLI.
    Parameters: completed_cli - session harness; deliveries - local Git roots.
    Returns: None.
    """
    print(f"completed_cli={object.__repr__(completed_cli)} deliveries={deliveries}")
    notes, _, _ = completed_cli
    primary, remote, earlier, later, base, first, *_ = deliveries
    (earlier / "follow-up.txt").write_text("another change\n")
    _git(earlier, "add", "follow-up.txt")
    _git(earlier, "commit", "-m", "follow up")
    _git(primary, "merge", "--no-ff", "earlier")
    last = _git(primary, "rev-parse", "HEAD")
    panel = notes.job_coordinator.panel
    panel.review_push_jobs.clear()
    assert panel.sync_review_push(str(primary), discover=True)
    notes.open_queued_push_review()
    review = notes.review_controller
    for tip, file in ((first, "earlier.txt"), (last, "follow-up.txt")):
        plain, _ = notes_overlay_markup(review.overlay.last_text())
        assert f"▶ earlier · {tip[:8]}" in plain
        assert "earlier.txt" in plain and "follow-up.txt" in plain
        assert "later.txt" not in plain and "guide.txt" not in plain
        assert [item.path for item in review.workspace.files] == [file]
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
    review.skip_walkthrough()
    assert "1 committed target" in review.overlay.last_text()
    review.handle_key(ecodes.KEY_ENTER)
    assert _git(remote, "rev-parse", "master") == first
    assert [item.path for item in review.workspace.files] == ["follow-up.txt"]
    review.handle_key(ecodes.KEY_ESC)
    print(None)


@pytest.mark.parametrize("owner", ["closed", "ambiguous"])
def test_saved_ownership(completed_cli, deliveries, tmp_path, owner):
    """Keep archived exact roots together and isolate conflicting live claims.
    Parameters: completed_cli - session harness; deliveries - local Git roots; tmp_path - isolated tracker;
        owner - archived terminal or multiple claimants to its checkout.
    Returns: None.
    """
    print(f"completed_cli={object.__repr__(completed_cli)} deliveries={deliveries} tmp_path={tmp_path} owner={owner}")
    notes, other, linked = completed_cli
    primary, remote, earlier, later, base, *_ = deliveries
    state = tmp_path / "tracker"
    if owner == "closed":
        _write_snapshot(state, [])
        (state / "sessions").mkdir(exist_ok=True)
        (state / "sessions/registry.json").write_text('{"sessions":{"old":{"tmux_name":"acc-old"}}}')
        (state / "workflow").mkdir()
        (state / "workflow/old.123.previous.md").write_text(
            f"## Edited worktrees\n- `{linked}`\n- {later}\n## Other\n- {earlier}\n"
        )
    else:
        _write_snapshot(state, [
            _session_row("acc-one", "", "DONE", review_worktrees=[str(linked), str(later)]),
            _session_row("acc-peer", "", "DONE", review_worktrees=[str(linked), str(earlier)]),
        ])
    notes.open_queued_push_review()
    review = notes.review_controller
    plain, _ = notes_overlay_markup(review.overlay.last_text())
    if owner == "closed":
        assert "Queued review 1/2 · acc-old" in plain and "WORKTREES 1/2" in plain
        assert "later.txt" in plain and "earlier.txt" not in plain
    else:
        assert "Queued review 1/3" in plain and "WORKTREES" not in plain
        review.handle_key(ecodes.KEY_DOWN, ctrl_down=True)
        assert review.workspace.root == linked
    review.handle_key(ecodes.KEY_ESC)
    assert _git(remote, "rev-parse", "master") == base
    print(None)
