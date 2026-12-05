"""Workspace assignment, placement, startup recovery, and cleanup tests."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from evdev import ecodes

from src.hotkey.modifier_tracker import ModifierTracker
from src.hotkey.notes_agent_launch import (
    SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV,
)
from src.hotkey.notes_mode import _default_agent_launcher
from src.notes.notes_store import NotesStore
from src.notes.primary_monitor import (
    PRIMARY_MONITOR_ENV,
    refresh_primary_monitor,
    reset_primary_monitor_cache,
    resolve_primary_monitor,
)
from src.overlay.notes_display import RED_FG_END, RED_FG_MARKER
from src.notes.workspace_runtime import (
    PHRASE_AUTOMATION_MONITOR_ENV,
    PHRASE_AUTOMATION_TILE_ENV,
    PHRASE_AUTOMATION_WORKSPACE_ENV,
    WORKSPACE_WINDOW_TITLE_ENV,
    build_workspace_launch_env,
    claim_startup_open_for_boot,
    close_tmux_attached_window,
    close_platform_window,
    deactivate_session_by_id,
    deactivate_session_by_note_id,
    monitor_label,
    move_window_to_workspace,
    open_live_in_progress_sessions,
    place_window_in_workspace,
    resolve_tmux_kitty_platform_window_id,
    switch_to_workspace,
    tile_label,
    workspace_label,
)
from tests.test_notes_mode import _controller, _event


def _project_note_controller(tmp_path, *, in_progress=False):
    controller, overlay, store = _controller(
        tmp_path,
        notes=() if in_progress else ["ship it"],
        in_progress=["ship it"] if in_progress else (),
    )
    project = store.add_project("web", (10, 20, 30))
    assert project is not None
    target_store = controller.in_progress_store if in_progress else store
    assert target_store is not None
    target_store.set_project_at(0, project.id)
    return controller, overlay, store, project, target_store


def test_project_workspace_is_optional_and_persists(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("web", (10, 20, 30))
    assert project is not None
    assert project.workspace is None

    updated = store.set_project_workspace(project.id, 4)

    assert updated is not None
    assert updated.workspace == 4
    assert store.read_projects()[0].workspace == 4
    assert store.read_projects()[0].as_dict()["workspace"] == 4


def test_workspace_placement_persists_in_store(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")

    placement = store.read_workspace_placement(4)
    assert placement.monitor == 2
    assert placement.tile == "right"


def test_project_workspace_rejects_values_outside_one_to_ten(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("web", (10, 20, 30))
    assert project is not None

    for workspace in (0, 11, "4"):
        try:
            store.set_project_workspace(project.id, workspace)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"workspace {workspace!r} should be rejected")


def test_project_menu_binds_workspace_with_left_modifier_chord(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_4),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    assert store.read_projects()[0].workspace == 4
    assert "W4" in overlay.last_update()


def test_project_menu_binds_workspace_monitor_for_project_workspace(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_2),
        shift_down=set(),
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    placement = store.read_workspace_placement(4)
    assert placement.monitor == 2
    assert "M2" in overlay.last_update()


def test_project_menu_binds_workspace_tile_for_project_workspace(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_R),
        shift_down=set(),
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    placement = store.read_workspace_placement(4)
    assert placement.tile == "right"
    assert "TILE-RIGHT" in overlay.last_update()


def test_project_menu_binds_workspace_one_with_right_control(tmp_path):
    controller, _overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        alt_down=False,
        left_alt_down=False,
        right_ctrl_down=True,
    )

    assert store.read_projects()[0].workspace == 1


def test_browse_arrow_navigation_does_not_read_workspace_placement(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    store.set_workspace_monitor(4, 2)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    reads: list[int] = []
    original = store.read_workspace_placement

    def counting_read(workspace: int):
        reads.append(workspace)
        return original(workspace)

    store.read_workspace_placement = counting_read  # type: ignore[method-assign]
    for _ in range(20):
        controller.handle(_event(ecodes.KEY_DOWN), shift_down=set())
    assert reads == []


def test_task_row_omits_project_placement_labels(tmp_path):
    controller, overlay, store, _project, _target = _project_note_controller(tmp_path)
    project = store.read_projects()[0]
    store.set_project_workspace(project.id, 4)
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")

    controller.open_for_trigger(ecodes.KEY_DOWN)
    text = overlay.last_update()

    assert "ship it" in text
    for line in text.splitlines():
        if "ship it" in line:
            assert "W4" not in line
            assert "M2" not in line
            assert "TILE" not in line


def test_project_menu_v_toggles_vibe_mode_and_tags_name(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert store.read_projects()[0].vibe is False
    assert "VIBE MODE" not in overlay.last_update()

    controller.handle(_event(ecodes.KEY_V), shift_down=set())

    assert store.read_projects()[0].vibe is True
    assert "VIBE MODE" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_V), shift_down=set())
    assert store.read_projects()[0].vibe is False
    assert "VIBE MODE" not in overlay.last_update()


def test_project_menu_vibe_tag_survives_reopen(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_vibe(project.id, True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert "VIBE MODE" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert "VIBE MODE" in overlay.last_update()


def test_fresh_agent_launch_receives_workspace_placement_env(tmp_path):
    controller, _overlay, store, project, _target = _project_note_controller(tmp_path)
    # The send flow's repo gate only launches notes whose project resolves to
    # a real repository path; untagged/pathless projects open the picker.
    store.set_project_path(project.id, str(tmp_path))
    store.set_project_workspace(project.id, 4)
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")
    store.update_text_and_metadata_at(
        0,
        "ship it",
        deadline=None,
        notify=True,
        priority=None,
        project=project.id,
        agent_harness="ca",
        agent_model="gpt-6-astra",
        agent_effort="high",
    )
    launcher = MagicMock()
    controller.agent_launcher = launcher
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_WORKSPACE_ENV] == "4"
    assert extra_env[PHRASE_AUTOMATION_MONITOR_ENV] == "2"
    assert extra_env[PHRASE_AUTOMATION_TILE_ENV] == "right"
    assert WORKSPACE_WINDOW_TITLE_ENV not in extra_env


def test_recovered_agent_attach_receives_workspace_env(tmp_path, monkeypatch):
    controller, _overlay, store, project, _target = _project_note_controller(
        tmp_path, in_progress=True
    )
    store.set_project_workspace(project.id, 4)
    # Double the desktop switch: unstubbed it ran a real ``xdotool set_desktop``
    # and moved the operator to another workspace mid-suite.
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.switch_to_workspace",
        lambda _workspace, logger=None: True,
    )
    launcher = MagicMock()
    controller.agent_launcher = launcher
    controller.set_agent_session_provider(lambda _note_id: "session-42")
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert launcher.call_args.args[0] == [
        "agent-command-center",
        "sessions",
        "attach",
        "session-42",
    ]
    extra_env = launcher.call_args.args[2]
    assert extra_env[PHRASE_AUTOMATION_WORKSPACE_ENV] == "4"
    assert extra_env[SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV] == "1"


def test_recovered_agent_attach_switches_to_project_workspace_before_launch(
    tmp_path, monkeypatch
):
    """Interactive reopen must create the attach on the project's workspace."""
    controller, _overlay, store, project, _target = _project_note_controller(
        tmp_path, in_progress=True
    )
    store.set_project_workspace(project.id, 4)
    controller.set_agent_session_provider(lambda _note_id: "session-42")
    controller.set_live_tmux_provider(lambda _note_id: "acc-session-42")
    monkeypatch.setattr(controller, "_resolve_session_window", lambda *_args: 0)
    monkeypatch.setattr(controller, "_wait_for_session_window", lambda *_args, **_kwargs: 0)
    actions: list[tuple[str, object]] = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.switch_to_workspace",
        lambda workspace, logger=None: actions.append(("switch", workspace)) or True,
    )
    controller.agent_launcher = lambda _argv, _cwd, env: actions.append(
        ("launch", env[PHRASE_AUTOMATION_WORKSPACE_ENV])
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert actions == [("switch", 4), ("launch", "4")]


def test_open_agent_window_moves_to_project_workspace_before_activation(
    tmp_path, monkeypatch
):
    """A visible attach on the wrong desktop is restored to its project desktop."""
    controller, _overlay, store, project, _target = _project_note_controller(
        tmp_path, in_progress=True
    )
    store.set_project_workspace(project.id, 4)
    controller.set_agent_session_provider(lambda _note_id: "session-42")
    controller.set_live_tmux_provider(lambda _note_id: "acc-session-42")
    monkeypatch.setattr(controller, "_resolve_session_window", lambda *_args: 4242)
    actions: list[tuple[str, object]] = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.move_window_to_workspace",
        lambda window_id, workspace, logger=None: actions.append(
            ("move", (window_id, workspace))
        )
        or True,
    )
    monkeypatch.setattr(
        "src.hotkey.notes_mode_agent_launch.activate_window",
        lambda window_id, logger=None: actions.append(("activate", window_id)) or True,
    )
    controller.agent_launcher = MagicMock()
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())

    assert actions == [("move", ("4242", 4)), ("activate", "4242")]
    controller.agent_launcher.assert_not_called()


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


def test_marking_done_stops_the_linked_tmux_session_off_thread(tmp_path):
    controller, _overlay, store, project, _target = _project_note_controller(
        tmp_path, in_progress=True
    )
    store.set_project_workspace(project.id, 4)
    stopped: list[str] = []
    controller.set_agent_session_provider(lambda _note_id: "session-42")
    controller.set_session_cleanup(
        lambda session_id: stopped.append(session_id),
        thread_runner=lambda target: target(),
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)

    controller.handle(_event(ecodes.KEY_RIGHT), shift_down=set())

    assert stopped == ["session-42"]


def test_workspace_runtime_builds_only_workspace_env_when_assigned():
    assert build_workspace_launch_env({"EXISTING": "yes"}, None) == {"EXISTING": "yes"}
    env = build_workspace_launch_env({"EXISTING": "yes"}, 4)
    assert env["EXISTING"] == "yes"
    assert env[PHRASE_AUTOMATION_WORKSPACE_ENV] == "4"
    assert WORKSPACE_WINDOW_TITLE_ENV not in env
    assert workspace_label(None) == ""
    assert workspace_label(4) == "W4"
    assert monitor_label(2) == "M2"
    assert tile_label("right") == "TILE-RIGHT"


def test_build_workspace_launch_env_includes_monitor_and_tile():
    env = build_workspace_launch_env(None, 4, monitor=2, tile="right")
    assert env[PHRASE_AUTOMATION_WORKSPACE_ENV] == "4"
    assert env[PHRASE_AUTOMATION_MONITOR_ENV] == "2"
    assert env[PHRASE_AUTOMATION_TILE_ENV] == "right"


class _FakeDesktop:
    """Simulate xdotool window search/move/query against mutable X state.

    ``windows`` maps window id -> 0-based desktop. ``scans`` is a queue of
    window-id lists returned by successive ``search --pid`` calls (the last
    entry repeats once the queue empties), letting tests replay the real-world
    race where an early transient window id is replaced by the final one.
    """

    def __init__(self, windows: dict[str, int], scans: list[list[str]]):
        self.windows = dict(windows)
        self.scans = list(scans)
        self.calls: list[list[str]] = []
        self.sleeps: list[float] = []

    def run(self, command, **_kwargs):
        self.calls.append(command)
        action = command[1]
        if action == "search":
            ids = self.scans.pop(0) if len(self.scans) > 1 else self.scans[0]
            return MagicMock(returncode=0, stdout="".join(f"{w}\n" for w in ids))
        if action == "set_desktop_for_window":
            window_id, desktop = command[2], int(command[3])
            if window_id not in self.windows:
                return MagicMock(returncode=1, stdout="")
            self.windows[window_id] = desktop
            return MagicMock(returncode=0, stdout="")
        if action == "get_desktop_for_window":
            window_id = command[2]
            if window_id not in self.windows:
                return MagicMock(returncode=1, stdout="")
            return MagicMock(returncode=0, stdout=f"{self.windows[window_id]}\n")
        raise AssertionError(f"unexpected xdotool call: {command}")

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)


_XDOTOOL = lambda name: "/usr/bin/xdotool" if name == "xdotool" else None  # noqa: E731


def test_switch_to_workspace_uses_zero_based_x11_desktop():
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        return MagicMock(returncode=0)

    assert switch_to_workspace(4, which=_XDOTOOL, run=run)
    assert calls == [["/usr/bin/xdotool", "set_desktop", "3"]]


def test_move_existing_window_uses_project_workspace():
    fake = _FakeDesktop({"4242": 0}, scans=[["4242"]])

    assert move_window_to_workspace(
        "4242",
        4,
        which=_XDOTOOL,
        run=fake.run,
    )
    assert fake.windows["4242"] == 3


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


def test_default_agent_launcher_pipeline_passes_monitor_and_tile(tmp_path, monkeypatch):
    cwd = str(tmp_path)
    argv = ["ga", "ship it"]
    extra = {
        PHRASE_AUTOMATION_WORKSPACE_ENV: "4",
        PHRASE_AUTOMATION_MONITOR_ENV: "2",
        PHRASE_AUTOMATION_TILE_ENV: "right",
    }
    captured: list[dict[str, object]] = []

    def fake_launch_terminal_window(*_args, **kwargs):
        captured.append(kwargs)
        return True

    # Patch at the defining module: _default_agent_launcher resolves
    # launch_terminal_window from notes_agent_launch globals, not the notes_mode
    # re-export. A re-export-only patch leaves captured empty and opens a real
    # terminal window on the desktop.
    monkeypatch.setattr(
        "src.hotkey.notes_agent_launch.launch_terminal_window",
        fake_launch_terminal_window,
    )
    _default_agent_launcher(argv, cwd, extra_env=extra)

    assert len(captured) == 1
    kwargs = captured[0]
    assert kwargs["workspace"] == 4
    assert kwargs["monitor"] == 2
    assert kwargs["tile"] == "right"


def test_session_attach_defer_flag_disables_pid_placement_only(tmp_path, monkeypatch):
    """Resolved session restores must not start the unreliable PID placer."""
    extra = {
        PHRASE_AUTOMATION_WORKSPACE_ENV: "4",
        PHRASE_AUTOMATION_MONITOR_ENV: "2",
        PHRASE_AUTOMATION_TILE_ENV: "right",
        SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV: "1",
    }
    captured: list[dict[str, object]] = []

    monkeypatch.setattr(
        "src.hotkey.notes_agent_launch.launch_terminal_window",
        lambda *_args, **kwargs: captured.append(kwargs) or True,
    )

    _default_agent_launcher(
        ["agent-command-center", "sessions", "attach", "session-42"],
        str(tmp_path),
        extra_env=extra,
    )

    assert len(captured) == 1
    kwargs = captured[0]
    assert kwargs["workspace"] is None
    assert kwargs["monitor"] is None
    assert kwargs["tile"] is None
    child_env = kwargs["extra_env"]
    assert child_env[PHRASE_AUTOMATION_WORKSPACE_ENV] == "4"
    assert child_env[PHRASE_AUTOMATION_MONITOR_ENV] == "2"
    assert child_env[PHRASE_AUTOMATION_TILE_ENV] == "right"
    assert SESSION_ATTACH_DEFER_TERMINAL_PLACEMENT_ENV not in child_env


def test_startup_opens_only_live_unattached_in_progress_sessions():
    launched: list[tuple] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    projects = [project]
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        },
        {
            "id": "session-missing",
            "tmux_name": "acc-codex-missing",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        },
    ]
    placement = MagicMock(monitor=2, tile="right")

    opened = open_live_in_progress_sessions(
        notes,
        projects,
        session_rows=rows,
        has_session=lambda name: name == "acc-codex-live",
        attached=lambda _name: False,
        workspace_placement=lambda _workspace: placement,
        launch_window=lambda argv, cwd, _title, workspace, monitor=None, tile=None: (
            launched.append((argv, cwd, workspace, monitor, tile))
        ),
    )

    assert opened == 1
    assert launched == [
        (
            ["tmux", "attach", "-t", "acc-codex-live"],
            "/repo/web",
            4,
            2,
            "right",
        )
    ]


def test_startup_opens_only_feature_matched_duplicate_note_session():
    """Reboot startup must not open every tmux row sharing one note id."""
    launched: list[str] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    rows = [
        {
            "id": "session-correct",
            "kind": "codex",
            "tmux_name": "acc-codex-correct",
            "project_path": "/repo/web",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-correct",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live",
            },
        },
        {
            "id": "session-ghost",
            "kind": "codex",
            "tmux_name": "acc-codex-ghost",
            "project_path": "/repo/other",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-ghost",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live",
            },
        },
    ]
    agents = [
        {
            "kind": "codex",
            "feature_key": "feature-correct",
            "phrase_automation_note_id": "note-live",
            "active_turn": True,
        }
    ]

    opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        tracker_agents=agents,
        has_session=lambda _name: True,
        attached=lambda _name: False,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
    )

    assert opened == 1
    assert launched == ["acc-codex-correct"]


def test_startup_refuses_ambiguous_duplicate_note_sessions():
    """A reboot must not resurrect multiple sessions with one direct note id."""
    launched: list[str] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    rows = [
        {
            "id": f"session-{suffix}",
            "kind": "codex",
            "tmux_name": f"acc-codex-{suffix}",
            "project_path": "/repo/web",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": f"feature-{suffix}",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live",
            },
        }
        for suffix in ("alpha", "beta")
    ]

    opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        tracker_agents=[],
        has_session=lambda _name: True,
        attached=lambda _name: False,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
    )

    assert opened == 0
    assert launched == []


def test_app_reload_does_not_open_sessions_that_appeared_after_first_startup(
    tmp_path,
):
    """A later code reload must not resurrect sessions closed by the user."""
    marker = tmp_path / "state" / "workspace-startup.json"
    logger = MagicMock()
    launched: list[str] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    rows = [
        {
            "id": "session-dead",
            "tmux_name": "acc-codex-dead",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        }
    ]

    def claim():
        return claim_startup_open_for_boot(
            boot_id=lambda: "boot-aaa", marker_path=marker
        )

    first_opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        has_session=lambda _name: False,
        attached=lambda _name: False,
        claim=claim,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
        logger=logger,
    )
    reload_opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        has_session=lambda _name: True,
        attached=lambda _name: False,
        claim=claim,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
        logger=logger,
    )

    assert first_opened == 0
    assert reload_opened == 0
    assert launched == []
    assert marker.exists()
    logger.info.assert_any_call(
        "workspace_runtime.py:startup_open_claim_accepted",
        reason="first_app_start_this_boot",
    )
    logger.info.assert_any_call(
        "workspace_runtime.py:startup_open_claim_refused",
        reason="already_opened_this_boot",
    )


def test_startup_claims_once_and_only_when_opening():
    launched: list[str] = []
    claims: list[bool] = []
    notes = [
        MagicMock(id="note-a", project="project-web"),
        MagicMock(id="note-b", project="project-web"),
    ]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    rows = [
        {
            "id": f"session-{note_id}",
            "tmux_name": f"acc-codex-{note_id}",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id},
        }
        for note_id in ("note-a", "note-b")
    ]

    opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        has_session=lambda _name: True,
        attached=lambda _name: False,
        claim=lambda: claims.append(True) or True,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
    )

    assert opened == 2
    assert sorted(launched) == ["acc-codex-note-a", "acc-codex-note-b"]
    assert claims == [True]


def test_startup_refused_claim_opens_nothing():
    launched: list[str] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    project = MagicMock(id="project-web", workspace=4, path="/repo/web")
    project.name = "web"
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        }
    ]

    opened = open_live_in_progress_sessions(
        notes,
        [project],
        session_rows=rows,
        has_session=lambda _name: True,
        attached=lambda _name: False,
        claim=lambda: False,
        launch_window=lambda argv, *_args: launched.append(argv[-1]),
    )

    assert opened == 0
    assert launched == []


def test_startup_claim_fires_once_per_boot(tmp_path):
    marker = tmp_path / "state" / "workspace-startup.json"

    assert claim_startup_open_for_boot(
        boot_id=lambda: "boot-aaa", marker_path=marker
    )
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-aaa", marker_path=marker
    )
    assert claim_startup_open_for_boot(
        boot_id=lambda: "boot-bbb", marker_path=marker
    )
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-bbb", marker_path=marker
    )


def test_startup_claim_refuses_without_boot_id_or_writable_marker(tmp_path):
    marker = tmp_path / "state" / "workspace-startup.json"

    assert not claim_startup_open_for_boot(boot_id=lambda: "", marker_path=marker)
    assert not marker.exists()

    blocked = tmp_path / "occupied"
    blocked.write_text("file, not a directory", encoding="utf-8")
    assert not claim_startup_open_for_boot(
        boot_id=lambda: "boot-ccc", marker_path=blocked / "marker.json"
    )


def test_note_completion_can_deactivate_directly_linked_session():
    killed: list[str] = []
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"
            },
        }
    ]

    assert deactivate_session_by_note_id(
        "note-live",
        session_rows=rows,
        kill=lambda name: killed.append(name) or True,
        resolve_window=lambda _name: 0,
        close_window=lambda _wid: True,
    ) is True
    assert killed == ["acc-codex-live"]


def test_done_cleanup_resolves_then_kills_then_closes_one_kitty_window():
    """Shared Done cleanup closes the session's Kitty OS window after kill.

    Window identity is captured while the tmux session is still resolvable
    (before kill). Only that one platform window id is closed.
    """
    events: list[tuple[str, object]] = []
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"
            },
        }
    ]

    def resolve_window(tmux_name: str) -> int:
        events.append(("resolve", tmux_name))
        assert tmux_name == "acc-codex-live"
        return 0xABCDEF

    def kill(tmux_name: str) -> bool:
        events.append(("kill", tmux_name))
        return True

    def close_window(window_id: int) -> bool:
        events.append(("close", window_id))
        return True

    assert deactivate_session_by_note_id(
        "note-live",
        session_rows=rows,
        kill=kill,
        resolve_window=resolve_window,
        close_window=close_window,
    ) is True
    assert events == [
        ("resolve", "acc-codex-live"),
        ("kill", "acc-codex-live"),
        ("close", 0xABCDEF),
    ]


def test_done_cleanup_by_session_id_uses_same_resolve_kill_close_order():
    """Right-arrow notes path (session id) shares the same cleanup order."""
    events: list[tuple[str, object]] = []
    rows = [
        {
            "id": "session-42",
            "tmux_name": "acc-session-42",
        }
    ]

    assert deactivate_session_by_id(
        "session-42",
        session_rows=rows,
        kill=lambda name: events.append(("kill", name)) or True,
        resolve_window=lambda name: events.append(("resolve", name)) or 99,
        close_window=lambda wid: events.append(("close", wid)) or True,
    ) is True
    assert events == [
        ("resolve", "acc-session-42"),
        ("kill", "acc-session-42"),
        ("close", 99),
    ]


def test_done_cleanup_skips_close_when_window_unresolved():
    """Missing Kitty window must not fail Done; kill still runs, no close."""
    killed: list[str] = []
    closed: list[int] = []
    rows = [
        {
            "id": "session-orphan",
            "tmux_name": "acc-orphan",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-orphan"
            },
        }
    ]

    assert deactivate_session_by_note_id(
        "note-orphan",
        session_rows=rows,
        kill=lambda name: killed.append(name) or True,
        resolve_window=lambda _name: 0,
        close_window=lambda wid: closed.append(wid) or True,
    ) is True
    assert killed == ["acc-orphan"]
    assert closed == []


def test_done_cleanup_does_not_close_unrelated_window_ids():
    """Only the resolved id for this session is closed — never a sibling list."""
    closed: list[int] = []
    rows = [
        {
            "id": "session-a",
            "tmux_name": "acc-a",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-a"
            },
        },
        {
            "id": "session-b",
            "tmux_name": "acc-b",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-b"
            },
        },
    ]
    windows = {"acc-a": 111, "acc-b": 222}

    assert deactivate_session_by_note_id(
        "note-a",
        session_rows=rows,
        kill=lambda _name: True,
        resolve_window=lambda name: windows[name],
        close_window=lambda wid: closed.append(wid) or True,
    ) is True
    assert closed == [111]


def test_close_platform_window_uses_xdotool_windowclose():
    """Real close helper issues ``xdotool windowclose`` for one id."""
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(list(command))
        return MagicMock(returncode=0, stdout="", stderr="")

    assert close_platform_window(
        0xABC,
        which=lambda name: "/usr/bin/xdotool" if name == "xdotool" else None,
        run=run,
    ) is True
    assert calls == [["/usr/bin/xdotool", "windowclose", "2748"]]


def test_bench_window_close_resolves_then_closes_without_killing_tmux():
    """Benching detaches one Kitty window while leaving its tmux session alive."""
    events: list[tuple[str, object]] = []

    def resolve_window(tmux_name: str) -> int:
        events.append(("resolve", tmux_name))
        return 0xBEEF

    def close_window(window_id: int) -> bool:
        events.append(("close", window_id))
        return True

    assert close_tmux_attached_window(
        "acc-bench",
        resolve_window=resolve_window,
        close_window=close_window,
    ) is True
    assert events == [("resolve", "acc-bench"), ("close", 0xBEEF)]


def test_close_platform_window_soft_fails_without_xdotool():
    """Missing xdotool must not raise; Done cleanup stays best-effort."""
    assert close_platform_window(123, which=lambda _name: None) is False


def test_resolve_tmux_kitty_platform_window_id_uses_targets():
    """Default resolver returns the first non-zero platform id for the session."""
    from src.notes.kitty_outline import KittyOutlineTarget

    targets = [
        KittyOutlineTarget(
            note_id="n1",
            listen_on="unix:@kitty",
            window_id="1",
            platform_window_id=0,
        ),
        KittyOutlineTarget(
            note_id="n1",
            listen_on="unix:@kitty",
            window_id="2",
            platform_window_id=4242,
        ),
    ]
    got = resolve_tmux_kitty_platform_window_id(
        "acc-live",
        resolve_targets=lambda note_tmux, **_kw: targets,
    )
    assert got == 4242


def test_modifier_tracker_distinguishes_right_control_for_workspace_one():
    tracker = ModifierTracker()
    tracker.observe(_event(ecodes.KEY_LEFTCTRL, 1))
    assert tracker.left_ctrl_pressed is True
    tracker.observe(_event(ecodes.KEY_RIGHTCTRL, 1))
    assert tracker.ctrl_pressed is True
    assert tracker.right_ctrl_pressed is True
    tracker.observe(_event(ecodes.KEY_LEFTCTRL, 0))
    assert tracker.ctrl_pressed is True
    assert tracker.right_ctrl_pressed is True
    tracker.observe(_event(ecodes.KEY_RIGHTCTRL, 0))
    assert tracker.ctrl_pressed is False
    assert tracker.right_ctrl_pressed is False


def test_notes_installation_declares_xdotool_for_workspace_placement():
    installer = Path("install.sh").read_text(encoding="utf-8")
    assert 'install_apt_packages "notes workspace placement" xdotool' in installer
    assert "num-workspaces 10" not in installer
    assert "num-workspaces 9" not in installer
    assert "num-workspaces 11" not in installer
    assert "num-workspaces 12" not in installer
    assert 'gsettings set org.gnome.mutter dynamic-workspaces false' in installer


def test_notes_workspaces_do_not_write_a_gnome_workspace_count(tmp_path):
    """Drive configure_notes_workspaces; it must not raise the GNOME count.

    linux_hotkey_setup owns the static count of 8. The notes overlay may keep
    dynamic workspaces off, but it must not write num-workspaces to any value
    other than 8 — and currently writes no count at all.
    """
    calls = tmp_path / "gsettings.log"
    project_root = Path(__file__).resolve().parents[1]
    script = f"""
set -euo pipefail
source {project_root / 'install.sh'}
run_as_target() {{ printf '%s\\n' "$*" >> {calls}; }}
configure_notes_workspaces
"""
    proc = subprocess.run(
        ["bash", "-c", script],
        cwd=project_root,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    log = calls.read_text(encoding="utf-8") if calls.exists() else ""
    assert "gsettings set org.gnome.mutter dynamic-workspaces false" in log
    assert "num-workspaces 10" not in log
    assert "num-workspaces 9" not in log
    assert "org.gnome.desktop.wm.preferences num-workspaces" not in log


def test_fresh_terminal_defaults_to_the_main_monitor(monkeypatch):
    """A launch with no configured monitor still lands on the main monitor.

    Without the default the window manager opened the terminal on whichever
    monitor held the focused window, so starting agents while another app was
    focused on a side screen threw every new terminal onto that screen.
    Parameters: monkeypatch - launcher dependency fixture.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    captured: list[dict[str, object]] = []
    monkeypatch.setattr(
        "src.hotkey.notes_agent_launch.launch_terminal_window",
        lambda *_args, **kwargs: captured.append(kwargs) or True,
    )

    _default_agent_launcher(["cca", "-m", "ship it"], "/repo/web")

    assert len(captured) == 1
    # 1 is the main monitor pinned by the ``pin_primary_monitor`` fixture.
    assert captured[0]["monitor"] == 1
    assert captured[0]["workspace"] == 6
    assert captured[0]["tile"] is None
    print(None)


def test_startup_reopen_defaults_to_the_main_monitor():
    """Sessions reopened after a reboot get the same main-monitor default."""
    launched: list[tuple[int | None, int | None, str | None]] = []
    notes = [MagicMock(id="note-live", project="project-web")]
    projects = [MagicMock(id="project-web", path="/repo/web", workspace=4)]
    rows = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "project_path": "/repo/web",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        }
    ]

    opened = open_live_in_progress_sessions(
        notes,
        projects,
        session_rows=rows,
        has_session=lambda name: name == "acc-codex-live",
        attached=lambda _name: False,
        workspace_placement=lambda _workspace: MagicMock(monitor=None, tile=None),
        launch_window=lambda _argv, _cwd, _title, workspace, monitor=None, tile=None: (
            launched.append((workspace, monitor, tile))
        ),
    )

    assert opened == 1
    assert launched == [(4, 1, None)]


def test_project_rows_show_the_default_main_monitor_in_red(tmp_path):
    """Every project advertises where its terminals open, even unconfigured."""
    controller, overlay, _store, _project, _target = _project_note_controller(
        tmp_path
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    rendered = overlay.last_update()
    # 1 is the fixture-pinned main monitor; the red run marks it as the
    # automatic default rather than a monitor the user assigned.
    assert f"{RED_FG_MARKER}M1{RED_FG_END}" in rendered


def test_configured_project_monitor_is_not_marked_as_a_default(tmp_path):
    """An assigned monitor keeps the plain label, so red always means default."""
    controller, overlay, store, project, _target = _project_note_controller(
        tmp_path
    )
    store.set_project_workspace(project.id, 4)
    store.set_workspace_monitor(4, 3)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    rendered = overlay.last_update()
    assert "W4 M3" in rendered
    assert RED_FG_MARKER not in rendered.split("W4 M3")[1].split("\n")[0]


def test_opening_the_notes_menu_rechecks_the_monitor_layout(tmp_path, monkeypatch):
    """The layout re-check runs on menu open so a moved screen is picked up."""
    controller, _overlay, _store, _project, _target = _project_note_controller(
        tmp_path
    )
    calls: list[str] = []
    monkeypatch.setattr(
        "src.hotkey.notes_mode.refresh_primary_monitor",
        lambda logger=None: calls.append("refresh") or 1,
    )

    controller.open_for_trigger(ecodes.KEY_DOWN)

    assert calls == ["refresh"]


def test_layout_recheck_costs_one_cached_query(monkeypatch):
    """The per-open re-check must stay a single tiny probe, not a full scan."""
    monkeypatch.delenv(PRIMARY_MONITOR_ENV, raising=False)
    reset_primary_monitor_cache()
    payload = (
        "DP-1 connected 3840x2160+0+0 (normal)\n"
        "DP-3 connected primary 3840x2160+0+2160 (normal)\n"
    )
    spawned: list[str] = []

    def fake_run(argv, **_kwargs):
        spawned.extend(str(a) for a in argv[1:])
        stdout = payload if "--query" in argv else ""
        return subprocess.CompletedProcess(argv, 0, stdout, "")

    which = lambda name: f"/usr/bin/{name}"
    # Prime the cache, then re-check: only the fingerprint may be spawned.
    resolve_primary_monitor(run=fake_run, which=which, environ={})
    spawned.clear()
    refresh_primary_monitor(run=fake_run, which=which, environ={})

    assert spawned == ["--current", "--query"]
    reset_primary_monitor_cache()
