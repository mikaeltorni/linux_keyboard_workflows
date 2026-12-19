"""Tests for test_project_workspaces: fresh scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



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
