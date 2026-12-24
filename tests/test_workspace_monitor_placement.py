"""Tests for MonitorWindowHotkeys D-Bus workspace monitor/tile placement."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.notes.workspace_monitor_placement import (
    MONITOR_WINDOW_HOTKEYS_BUS,
    MONITOR_WINDOW_HOTKEYS_INTERFACE,
    MONITOR_WINDOW_HOTKEYS_PATH,
    apply_workspace_monitor_placement,
    dbus_call_method,
    move_to_monitor_method,
    tile_half_method,
    tile_window_group,
    tile_window_group_after_close,
    tile_window_groups,
)
from src.notes.workspace_runtime import run_terminal_placement


def test_move_and_tile_methods_match_ctrl_back_tiler_surface():
    assert MONITOR_WINDOW_HOTKEYS_BUS == "org.gnome.shell.extensions.MonitorWindowHotkeys"
    assert MONITOR_WINDOW_HOTKEYS_PATH == "/org/gnome/shell/extensions/monitor_window_hotkeys"
    assert MONITOR_WINDOW_HOTKEYS_INTERFACE == "org.gnome.shell.extensions.MonitorWindowHotkeys"
    assert move_to_monitor_method(2) == "MoveToMonitor2"
    assert tile_half_method("right") == "TileRightHalf"


def test_apply_workspace_monitor_placement_targets_without_activation():
    calls: list[str] = []

    def activate(window_id, **_kwargs):
        calls.append(f"activate:{window_id}")
        return True

    def dbus_call(method_name, **kwargs):
        calls.append(f"dbus:{kwargs['window_id']}:{method_name}")
        return True

    apply_workspace_monitor_placement(
        ["123"],
        monitor=2,
        tile="right",
        activate=activate,
        dbus_call=dbus_call,
    )

    assert calls == [
        "dbus:123:MoveToMonitor2",
        "dbus:123:TileRightHalf",
    ]


def test_apply_workspace_monitor_placement_skips_when_unconfigured():
    calls: list[str] = []

    apply_workspace_monitor_placement(
        ["123"],
        activate=lambda *_a, **_k: calls.append("activate") or True,
        dbus_call=lambda method, **_k: calls.append(method),
    )

    assert calls == []


def test_run_terminal_placement_orders_workspace_monitor_then_tile():
    calls: list[str] = []

    def workspace(pid, workspace_value, **_kwargs):
        calls.append(f"workspace:{pid}:{workspace_value}")
        return ["55"]

    def placement(window_ids, *, monitor=None, tile=None, **_kwargs):
        calls.append(f"monitor:{window_ids}:{monitor}:{tile}")

    from unittest.mock import patch

    with (
        patch("src.notes.workspace_runtime.place_window_in_workspace", side_effect=workspace),
        patch(
            "src.notes.workspace_runtime.apply_workspace_monitor_placement",
            side_effect=placement,
        ),
        patch(
            "src.notes.workspace_runtime.tile_window_group",
            side_effect=lambda window_id, **_kwargs: calls.append(f"grid:{window_id}"),
        ),
    ):
        run_terminal_placement(99, workspace=4, monitor=2, tile="right")

    assert calls == ["workspace:99:4", "monitor:['55']:2:right", "grid:55"]


def test_dbus_call_method_uses_gdbus_session_surface():
    captured: list[list[str]] = []

    def run(command, **_kwargs):
        captured.append(command)
        return MagicMock(returncode=0)

    assert dbus_call_method(
        "TileRightHalf",
        which=lambda name: "/usr/bin/gdbus" if name == "gdbus" else None,
        run=run,
    )

    assert captured == [[
        "/usr/bin/gdbus",
        "call",
        "--session",
        "--dest",
        MONITOR_WINDOW_HOTKEYS_BUS,
        "--object-path",
        MONITOR_WINDOW_HOTKEYS_PATH,
        "--method",
        f"{MONITOR_WINDOW_HOTKEYS_INTERFACE}.TileRightHalf",
    ]]

def test_background_dbus_call_targets_xid_and_never_falls_back():
    import subprocess
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "UnknownMethod")
    assert not dbus_call_method("TileLeftHalf", window_id="0x2a",
                                which=lambda name: name, run=run)
    assert len(calls) == 1
    assert calls[0][-3:] == [
        f"{MONITOR_WINDOW_HOTKEYS_INTERFACE}.PerformWindowAction", "0x2a", "TileLeftHalf"]


def test_tile_window_group_targets_background_xid_without_activation():
    commands = []
    assert tile_window_group(
        "0x2a",
        which=lambda name: "/usr/bin/gdbus" if name == "gdbus" else None,
        run=lambda command, **_kwargs: commands.append(command) or MagicMock(returncode=0),
    )
    assert commands[0][-2:] == [
        "org.gnome.shell.extensions.AutomaticWindowTiling.TileWindowGroup",
        "0x2a",
    ]
    assert "windowactivate" not in commands[0]


def test_tile_window_groups_sends_all_xids_to_one_background_request():
    commands = []
    assert tile_window_groups(
        ["0x2a", "0x2b"],
        which=lambda name: "/usr/bin/gdbus" if name == "gdbus" else None,
        run=lambda command, **_kwargs: commands.append(command) or MagicMock(returncode=0),
    )
    assert len(commands) == 1
    assert commands[0][-2:] == [
        "org.gnome.shell.extensions.AutomaticWindowTiling.TileWindowGroups",
        "['0x2a', '0x2b']",
    ]


def test_tile_window_group_after_close_sends_resolved_xid_to_background_method():
    """Schedule Super+T retiling for one closing X11 window through D-Bus.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    commands = []
    assert tile_window_group_after_close(
        400,
        which=lambda name: "/usr/bin/gdbus" if name == "gdbus" else None,
        run=lambda command, **_kwargs: commands.append(command) or MagicMock(returncode=0),
    )
    assert len(commands) == 1
    assert commands[0][-2:] == [
        "org.gnome.shell.extensions.AutomaticWindowTiling.TileWindowGroupAfterClose",
        "400",
    ]
    assert "windowactivate" not in commands[0]
    print(None)
