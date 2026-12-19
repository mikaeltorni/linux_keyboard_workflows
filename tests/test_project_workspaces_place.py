"""Tests for test_project_workspaces: place scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_place_window_moves_launched_pid_to_zero_based_workspace():
    fake = _FakeDesktop({"123": 0}, scans=[["123"]])

    assert place_window_in_workspace(
        5678,
        4,
        which=_XDOTOOL,
        run=fake.run,
        sleep=fake.sleep,
    ) == ["123"]
    assert fake.windows["123"] == 3
    assert ["/usr/bin/xdotool", "set_desktop_for_window", "123", "3"] in fake.calls
    # Placement re-scans until two consecutive scans agree with every window
    # verified on the target desktop, so the move is confirmed, not fire-and-forget.
    searches = [c for c in fake.calls if c[1] == "search"]
    assert len(searches) >= 2




def test_place_window_catches_replacement_window_after_transient_dies():
    # Regression: kitty briefly exposes a transient window id at startup; the
    # real OS window appears afterwards. A single-shot move relocated only the
    # transient window, leaving the session on the launch workspace.
    fake = _FakeDesktop({"495": 3, "499": 3}, scans=[["495"], ["499"]])

    def run(command, **kwargs):
        result = fake.run(command, **kwargs)
        if command[1] == "set_desktop_for_window" and command[2] == "495":
            del fake.windows["495"]  # transient window destroyed after move
        return result

    placed = place_window_in_workspace(
        5678,
        1,
        which=_XDOTOOL,
        run=run,
        sleep=fake.sleep,
    )

    assert placed == ["499"]
    assert fake.windows["499"] == 0
    assert ["/usr/bin/xdotool", "set_desktop_for_window", "499", "0"] in fake.calls




def test_place_window_warns_when_moves_never_verify():
    fake = _FakeDesktop({}, scans=[["777"]])  # window never queryable/movable
    logger = MagicMock()

    placed = place_window_in_workspace(
        5678,
        4,
        which=_XDOTOOL,
        run=fake.run,
        logger=logger,
        sleep=fake.sleep,
        attempts=3,
    )

    assert placed == ["777"]
    assert logger.warn.call_args_list
    assert any(
        call.args and call.args[0] == "workspace_runtime.py:windows_place_unverified"
        for call in logger.warn.call_args_list
    )
    logger.info.assert_not_called()
