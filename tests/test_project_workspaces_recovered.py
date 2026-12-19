"""Tests for test_project_workspaces: recovered scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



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
