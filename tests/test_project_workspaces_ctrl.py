"""Tests for test_project_workspaces: ctrl scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_ctrl_shift_r_places_each_attach_on_its_project_workspace(
    tmp_path, monkeypatch
):
    """Bulk reopen places every real Kitty window after the full set is ready."""
    controller, _overlay, store = _controller(
        tmp_path, in_progress=["one", "two"]
    )
    projects = []
    for name, workspace in (("alpha", 2), ("beta", 4)):
        project = store.add_project(name, (10, 20, 30))
        assert project is not None
        store.set_project_workspace(project.id, workspace)
        projects.append(project)
    entries = controller.in_progress_store.read_entries_sorted()
    for index, project in enumerate(projects):
        controller.in_progress_store.set_project_at(index, project.id)

    sessions = {entry.id: f"session-{entry.text}" for entry in entries}
    controller.set_agent_session_provider(lambda note_id: sessions[note_id])
    controller.set_live_tmux_provider(lambda _note_id: "acc-live")
    window_ids = {entry.id: (index + 1) * 2002 for index, entry in enumerate(entries)}
    resolve_calls = {entry.id: 0 for entry in entries}

    def resolve_after_launch(note_id, _tmux_name):
        resolve_calls[note_id] += 1
        return window_ids[note_id] if resolve_calls[note_id] > 1 else 0

    monkeypatch.setattr(controller, "_resolve_session_window", resolve_after_launch)
    actions: list[tuple[str, object]] = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.switch_to_workspace",
        lambda workspace, logger=None: actions.append(("switch", workspace)) or True,
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.move_window_to_workspace",
        lambda window_id, workspace, logger=None: actions.append(
            ("move", (window_id, workspace))
        )
        or True,
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda _window_id, logger=None: True,
    )
    # Freshly opened windows are also pushed to the default main monitor
    # (pinned to 1 by the test fixture), so the D-Bus placement is doubled out
    # rather than moving the operator's real windows.
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.apply_workspace_monitor_placement",
        lambda window_ids, monitor=None, tile=None, **_kwargs: actions.append(
            ("monitor", (window_ids[0], monitor))
        ),
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.tile_window_group",
        lambda window_id, logger=None: actions.append(("grid", window_id)) or True,
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.tile_window_groups",
        lambda window_ids, logger=None: actions.append(("grids", tuple(window_ids))) or True,
    )
    controller.agent_launcher = lambda _argv, _cwd, env: actions.append(
        (
            "launch",
            (
                env[PHRASE_AUTOMATION_WORKSPACE_ENV],
                env.get("_NOTES_SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT"),
            ),
        )
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(
        _event(ecodes.KEY_R),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )

    # Reopen follows the browse list's own order, whose tie-break between two
    # notes created in the same instant is not fixed; derive the expectation
    # from that order instead of hardcoding one of the two valid sequences.
    workspace_by_note = {entry.id: workspace for entry, workspace in zip(entries, (2, 4))}
    expected: list[tuple[str, object]] = []
    for entry in controller.in_progress_entries:
        workspace = workspace_by_note[entry.id]
        expected.append(
            (
                "launch",
                (
                    str(workspace),
                    "1",
                ),
            )
        )
    for entry in controller.in_progress_entries:
        workspace = workspace_by_note[entry.id]
        window = str(window_ids[entry.id])
        expected += [
            ("move", (window, workspace)),
            # Every freshly opened window also goes to the default main
            # monitor (1 under the test fixture).
            ("monitor", (window, 1)),
        ]
    expected.append((
        "grids",
        tuple(str(window_ids[entry.id]) for entry in controller.in_progress_entries),
    ))
    assert actions == expected
    assert resolve_calls == {entry.id: 2 for entry in entries}




def test_ctrl_shift_r_dispatches_window_waits_off_the_hotkey_thread(tmp_path):
    """Window polling must never block the grabbed evdev event loop."""
    controller, _overlay, _store = _controller(tmp_path, in_progress=["one"])
    entry = controller.in_progress_store.read_entries_sorted()[0]
    controller.set_agent_session_provider(
        lambda note_id: "session-one" if note_id == entry.id else None
    )
    queued: list[object] = []
    controller._session_open_thread_runner = queued.append
    controller.agent_launcher = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    decision = controller.handle(
        _event(ecodes.KEY_R),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
    )

    assert decision == (False, None, None)
    assert len(queued) == 1
    controller.agent_launcher.assert_not_called()
