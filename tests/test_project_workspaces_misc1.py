"""Tests for test_project_workspaces: misc1 scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_workspace_placement_persists_in_store(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    store.set_workspace_monitor(4, 2)
    store.set_workspace_tile(4, "right")

    placement = store.read_workspace_placement(4)
    assert placement.monitor == 2
    assert placement.tile == "right"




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
