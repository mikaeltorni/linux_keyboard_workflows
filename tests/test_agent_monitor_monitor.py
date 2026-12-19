"""Tests for test_agent_monitor: monitor scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



def test_monitor_reuses_pane_snapshot_between_expensive_polls():
    """Sub-second tracker polls must not recapture every live tmux pane."""
    captures: list[str] = []
    pane = {"value": "first pane snapshot"}
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-one"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {"acc-codex-one": "First title"},
        capture_pane_tail=lambda session: captures.append(session) or pane["value"],
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW, refresh_panes=True)
    pane["value"] = "uncaptured second snapshot"
    runner.poll_once(now=NOW + timedelta(seconds=0.25), refresh_panes=False)

    assert captures == ["acc-codex-one"]
    assert runner._cached_pane_texts == {"acc-codex-one": "first pane snapshot"}




def test_monitor_forces_pane_refresh_when_live_fleet_changes():
    """A newly launched session must not wait for the slower pane cadence."""
    sessions = ["acc-codex-one"]
    captures: list[str] = []
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: list(sessions),
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda session: captures.append(session) or "pane",
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW, refresh_panes=True)
    sessions.append("acc-codex-two")
    runner.poll_once(now=NOW + timedelta(seconds=0.25), refresh_panes=False)

    assert captures == ["acc-codex-one", "acc-codex-one", "acc-codex-two"]




def test_monitor_exposes_persisted_registry_session_ids_for_handoff_notes():
    """Enter can ask ACC to restore a linked session whose tmux pane is absent."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-live",
            "tmux_name": "acc-codex-live",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-live"},
        },
        {
            "id": "session-stale",
            "tmux_name": "acc-codex-stale",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-stale"},
        },
    ]
    linked = registry_rows_with_phrase_automation_link(registry)
    runner._update_attachable_session_ids([], registry, linked, {"acc-codex-live"})

    assert runner.get_attachable_session_id("note-live") == "session-live"
    assert runner.get_attachable_session_id("note-stale") == "session-stale"
    # Only the note whose tmux session is currently live exposes a live name;
    # the stale note is attachable (persisted) but owns no on-screen window.
    assert runner.get_live_tmux_session("note-live") == "acc-codex-live"
    assert runner.get_live_tmux_session("note-stale") is None
    assert runner.get_live_tmux_session("") is None




def test_monitor_prefers_active_feature_key_for_duplicate_direct_note_links():
    """A duplicate direct link must resolve to the active tracker instance."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-correct",
            "kind": "codex",
            "tmux_name": "acc-codex-correct",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-correct",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-shared",
            },
        },
        {
            "id": "session-ghost",
            "kind": "codex",
            "tmux_name": "acc-codex-ghost",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-ghost",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-shared",
            },
        },
    ]
    agents = [
        {
            "kind": "codex",
            "feature_key": "feature-correct",
            "phrase_automation_note_id": "note-shared",
            "active_turn": True,
        }
    ]

    runner._update_attachable_session_ids(
        agents,
        registry,
        registry_rows_with_phrase_automation_link(registry),
        {"acc-codex-correct", "acc-codex-ghost"},
        tmux_titles={
            "acc-codex-correct": "Correct AI title · phrase_automation",
            "acc-codex-ghost": "Ghost AI title · programming_prompts",
        },
    )

    assert runner.get_attachable_session_id("note-shared") == "session-correct"
    assert (
        runner.get_live_title("note-shared")
        == "Correct AI title · phrase_automation"
    )




def test_monitor_refuses_ambiguous_duplicate_direct_note_links():
    """Without exact live identity, duplicate direct links must fail closed."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": f"session-{suffix}",
            "kind": "codex",
            "tmux_name": f"acc-codex-{suffix}",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": f"feature-{suffix}",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-shared",
            },
        }
        for suffix in ("alpha", "beta")
    ]

    runner._update_attachable_session_ids(
        [],
        registry,
        registry_rows_with_phrase_automation_link(registry),
        {"acc-codex-alpha", "acc-codex-beta"},
        tmux_titles={
            "acc-codex-alpha": "Alpha title",
            "acc-codex-beta": "Beta title",
        },
    )

    assert runner.get_attachable_session_id("note-shared") is None
    assert runner.get_live_title("note-shared") is None




def test_monitor_activity_uses_feature_matched_tmux_for_duplicate_note_links():
    """Pane activity must come from the feature-matched session, not row order."""
    registry = [
        {
            "id": "session-correct",
            "kind": "codex",
            "tmux_name": "acc-codex-correct",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-correct",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-shared",
            },
        },
        {
            "id": "session-ghost",
            "kind": "codex",
            "tmux_name": "acc-codex-ghost",
            "launch_env": {
                "CODEX_AGENT_FEATURE_KEY": "feature-ghost",
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-shared",
            },
        },
    ]
    agents = [
        {
            "kind": "codex",
            "feature_key": "feature-correct",
            "phrase_automation_note_id": "note-shared",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
        }
    ]

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions={"acc-codex-correct", "acc-codex-ghost"},
        registry=registry,
        tmux_writes={
            "acc-codex-correct": NOW - timedelta(seconds=3),
            "acc-codex-ghost": NOW - timedelta(minutes=2),
        },
        now=NOW,
    )

    assert mapped["note-shared"].last_activity_at == NOW - timedelta(seconds=3)




def test_monitor_links_session_ids_via_tracker_agents_when_registry_env_filtered():
    """Registry launch_env whitelists drop PHRASE_AUTOMATION_*; the tracker
    agent's note link plus its tmux token guess must still map the note to the
    live registry session id so Enter can attach."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-live",
            "kind": "codex",
            "tmux_name": "acc-codex-tok12345678",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "demo"},
        },
        {
            "id": "session-dead",
            "kind": "codex",
            "tmux_name": "acc-codex-gone",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "demo"},
        },
    ]
    agents = [
        {
            "kind": "codex",
            "token": "tok12345678",
            "phrase_automation_note_id": "note-agent",
            "phrase_automation_notes_file": "/tmp/notes.txt",
        },
        {
            "kind": "codex",
            "token": "gone",
            "phrase_automation_note_id": "note-dead",
            "phrase_automation_notes_file": "/tmp/notes.txt",
        },
    ]
    linked = registry_rows_with_phrase_automation_link(registry)
    assert linked == []  # env filtering removed the direct registry link
    runner._update_attachable_session_ids(
        agents, registry, linked, {"acc-codex-tok12345678"}
    )

    assert runner.get_attachable_session_id("note-agent") == "session-live"
    assert runner.get_attachable_session_id("note-dead") is None




def test_monitor_recovers_live_session_id_after_reboot_loses_direct_note_link():
    """Reboot recovery must attach through the same prompt-matched live agent.

    ACC registry rows and tracker agents retain their shared feature key across
    recovery, while the tracker can lose the direct phrase-automation note id.
    """
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-recovered",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-recovered",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "feature-recovered"},
        }
    ]
    agents = [
        {
            "kind": "codex",
            "feature_key": "feature-recovered",
            "cwd": "/proj/demo",
            "command": "codex 'keep this exact task linked'",
            "active_turn": True,
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-recovered",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="keep this exact task linked",
        )
    ]

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions={"acc-codex-recovered"},
        registry=registry,
        handoff_notes=handoff_notes,
        now=NOW,
    )

    runner._update_attachable_session_ids(
        agents,
        registry,
        [],
        {"acc-codex-recovered"},
        handoff_notes=handoff_notes,
    )

    assert mapped["note-recovered"].phase == AgentRunPhase.RUNNING
    assert runner.get_attachable_session_id("note-recovered") == "session-recovered"




def test_monitor_reboot_recovery_refuses_ambiguous_same_project_sessions():
    """A project-only fallback must never attach an in-progress row at random."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-alpha",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-alpha",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "feature-alpha"},
        },
        {
            "id": "session-beta",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-beta",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "feature-beta"},
        },
    ]
    agents = [
        {
            "kind": "codex",
            "feature_key": "feature-alpha",
            "cwd": "/proj/demo",
            "command": "codex 'different alpha task'",
            "active_turn": True,
        },
        {
            "kind": "codex",
            "feature_key": "feature-beta",
            "cwd": "/proj/demo",
            "command": "codex 'different beta task'",
            "active_turn": True,
        },
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-ambiguous",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="a task absent from both agents",
        )
    ]

    runner._update_attachable_session_ids(
        agents,
        registry,
        [],
        {"acc-codex-alpha", "acc-codex-beta"},
        handoff_notes=handoff_notes,
    )

    assert runner.get_attachable_session_id("note-ambiguous") is None




def test_monitor_recovers_inactive_registry_session_from_exact_handoff_prompt():
    """Pre-fix registry bookmarks remain attachable after reboot without tmux."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-bookmark",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-bookmark",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "feature-bookmark"},
            "launch_command": ["codex", "/goal", "restore this exact task"],
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-bookmark",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="restore this exact task",
        )
    ]

    runner._update_attachable_session_ids(
        [],
        registry,
        [],
        set(),
        handoff_notes=handoff_notes,
    )

    assert runner.get_attachable_session_id("note-bookmark") == "session-bookmark"




def test_monitor_recovers_live_title_with_exact_handoff_prompt():
    """Exact-prompt reboot recovery keeps the matched live title with its note."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": "session-title",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-title",
            "launch_command": ["codex", "/goal", "restore the titled task"],
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-title",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="restore the titled task",
        )
    ]

    runner._update_attachable_session_ids(
        [],
        registry,
        [],
        {"acc-codex-title"},
        handoff_notes=handoff_notes,
        tmux_titles={"acc-codex-title": "Restore the titled task · demo"},
    )

    assert runner.get_attachable_session_id("note-title") == "session-title"
    assert runner.get_live_title("note-title") == "Restore the titled task · demo"




def test_monitor_inactive_registry_recovery_refuses_duplicate_prompt_matches():
    """Two inactive bookmarks with the same prompt must not be chosen at random."""
    runner = AgentMonitorRunner()
    registry = [
        {
            "id": f"session-{suffix}",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": f"acc-codex-{suffix}",
            "launch_command": ["codex", "/goal", "same task"],
        }
        for suffix in ("alpha", "beta")
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-duplicate",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="same task",
        )
    ]

    runner._update_attachable_session_ids(
        [],
        registry,
        [],
        set(),
        handoff_notes=handoff_notes,
    )

    assert runner.get_attachable_session_id("note-duplicate") is None




def test_monitor_persists_observed_live_title_through_sync_note_task():
    """Title changes are pushed once to the persistence callback, not repeated."""
    synced: list[tuple[str, str]] = []
    runner = AgentMonitorRunner(sync_note_task=lambda note_id, task: synced.append((note_id, task)))
    registry = [
        {
            "id": "session-title",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-title",
            "launch_command": ["codex", "/goal", "restore the titled task"],
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-title",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="restore the titled task",
        )
    ]
    for _ in range(2):
        runner._update_attachable_session_ids(
            [],
            registry,
            [],
            {"acc-codex-title"},
            handoff_notes=handoff_notes,
            tmux_titles={"acc-codex-title": "Restore the titled task · demo"},
        )

    assert synced == [("note-title", "Restore the titled task · demo")]

    runner._update_attachable_session_ids(
        [],
        registry,
        [],
        {"acc-codex-title"},
        handoff_notes=handoff_notes,
        tmux_titles={"acc-codex-title": "Retitled task · demo"},
    )
    assert synced[-1] == ("note-title", "Retitled task · demo")




def test_monitor_skips_titles_of_a_session_claimed_by_two_notes():
    """A session two notes resolved to publishes its title to neither.

    Regression: both notes were handed the same window title, so one agent's
    AI description and worktree name were persisted on a foreign task.
    """
    synced: list[tuple[str, str]] = []
    runner = AgentMonitorRunner(
        sync_note_task=lambda note_id, task: synced.append((note_id, task))
    )
    registry = [
        {
            "id": "session-shared",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-shared",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-one",
                "PHRASE_AUTOMATION_NOTES_FILE": "/tmp/notes.json",
            },
        },
        {
            "id": "session-shared-clone",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-shared",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "note-two",
                "PHRASE_AUTOMATION_NOTES_FILE": "/tmp/notes.json",
            },
        },
    ]

    runner._update_attachable_session_ids(
        [],
        registry,
        registry,
        {"acc-codex-shared"},
        handoff_notes=[],
        tmux_titles={
            "acc-codex-shared": "Shared task - demo - demo-wt-shared",
        },
    )

    assert synced == []




def test_monitor_does_not_clear_persisted_task_when_session_dies():
    """A vanished tmux session must not push an empty task over the stored one."""
    synced: list[tuple[str, str]] = []
    runner = AgentMonitorRunner(sync_note_task=lambda note_id, task: synced.append((note_id, task)))
    registry = [
        {
            "id": "session-title",
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-title",
            "launch_command": ["codex", "/goal", "restore the titled task"],
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-title",
            notes_file="/tmp/notes.json",
            project_path="/proj/demo",
            text="restore the titled task",
        )
    ]
    runner._update_attachable_session_ids(
        [], registry, [], {"acc-codex-title"},
        handoff_notes=handoff_notes,
        tmux_titles={"acc-codex-title": "Restore the titled task · demo"},
    )
    runner._update_attachable_session_ids(
        [], registry, [], set(), handoff_notes=handoff_notes, tmux_titles={},
    )

    assert synced == [("note-title", "Restore the titled task · demo")]
