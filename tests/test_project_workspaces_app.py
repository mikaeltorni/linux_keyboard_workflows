"""Tests for test_project_workspaces: app scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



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
