"""Tests for test_project_workspaces: startup scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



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
