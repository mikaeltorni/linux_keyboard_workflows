"""Tests for the tmux-backed agent monitor prototype."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from src.agent_monitor.attention_events import (
    classify_attention_payload,
    is_claude_attention_event,
    is_grok_attention_event,
    is_idle_claude_notification,
    synthesize_cline_clarify_payload,
)
from src.agent_monitor.attention_log_watcher import (
    NotifyLogTailState,
    ingest_attention_from_notify_logs,
    payload_from_notify_log_line,
)
from src.agent_monitor.attention_pulses import (
    PULSE_RETENTION_SECONDS,
    active_attention_note_ids,
    clear_in_memory_pulses_for_tests,
    latest_attention_pulse_at,
    record_attention_pulse,
)
from src.agent_monitor.last_activity import format_duration_compact, format_last_activity_ago
from src.agent_monitor.handoff_notes import HandoffNote, handoff_notes_from_stores
from src.agent_monitor.mapper import (
    DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    active_handoff_agents_by_note_id,
    contested_handoff_note_ids,
    map_tracker_agents_to_note_statuses,
    resolve_last_activity_at,
)
from src.overlay.notes_display import AGENT_PHASE_BADGE_COLORS, build_agent_badge
from src.agent_monitor.runner import (
    DEFAULT_PANE_POLL_SECONDS,
    DEFAULT_POLL_SECONDS,
    MIN_PANE_POLL_SECONDS,
    MIN_POLL_SECONDS,
    AgentMonitorRunner,
)
from src.agent_monitor.tmux_activity import (
    TmuxPaneActivityState,
    meaningful_pane_lines,
    pane_write_fingerprint,
    resolve_tmux_session_for_agent,
    update_tmux_pane_activity,
)
from src.agent_monitor.stale_pane import (
    live_text_box_draft_text,
    live_text_box_has_draft,
    strip_live_text_box_draft,
    strip_pane_styling,
)
from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
from src.agent_monitor.status_prefix import format_agent_status_prefix
from src.agent_monitor.tmux_probe import list_acc_tmux_sessions
from src.agent_monitor.tracker_state import registry_rows_with_phrase_automation_link
from src.notes.kitty_outline import resolve_outline_color


NOW = datetime(2026, 7, 10, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def pulses_path(tmp_path):
    """Isolated attention pulse store so tests never touch live tracker state."""
    return tmp_path / "attention_pulses.json"


@pytest.fixture(autouse=True)
def _clear_attention_pulses():
    clear_in_memory_pulses_for_tests()
    yield
    clear_in_memory_pulses_for_tests()


def test_shipped_monitor_poll_and_idle_thresholds_are_responsive_and_bounded():
    """Shipped defaults must repaint promptly without redundant subsecond work."""
    assert DEFAULT_POLL_SECONDS <= 1.0
    assert MIN_POLL_SECONDS <= 0.5
    assert DEFAULT_POLL_SECONDS >= MIN_POLL_SECONDS
    assert DEFAULT_PANE_POLL_SECONDS >= MIN_PANE_POLL_SECONDS
    assert DEFAULT_PANE_POLL_SECONDS >= DEFAULT_POLL_SECONDS
    assert DEFAULT_IDLE_DONE_THRESHOLD_SECONDS <= 1.0
    assert DEFAULT_IDLE_DONE_THRESHOLD_SECONDS > 0.0
    runner = AgentMonitorRunner()
    assert runner._poll_seconds == max(DEFAULT_POLL_SECONDS, MIN_POLL_SECONDS)
    assert runner._idle_done_threshold_seconds == DEFAULT_IDLE_DONE_THRESHOLD_SECONDS
    # Floor rejects values below MIN so custom settings cannot restore 4 Hz
    # mapping and overlay churn.
    fast = AgentMonitorRunner(poll_seconds=0.01)
    assert fast._poll_seconds == MIN_POLL_SECONDS
    assert fast._pane_poll_seconds == DEFAULT_PANE_POLL_SECONDS
    assert AGENT_PHASE_BADGE_COLORS["DRAFT"] == "84c32f"
    from src.notes.kitty_outline import resolve_outline_color

    outline = resolve_outline_color(None, "DRAFT")
    assert outline.hex_rgb == AGENT_PHASE_BADGE_COLORS["DRAFT"]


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


def test_format_duration_compact_units():
    assert format_duration_compact(5) == "5s"
    assert format_duration_compact(90) == "1m"
    assert format_duration_compact(3 * 3600 + 5) == "3h"
    assert format_duration_compact(4 * 86400 + 60) == "4d"


def test_format_last_activity_ago():
    text = format_last_activity_ago(NOW - timedelta(seconds=5), now=NOW)
    assert text == "5s ago"


def test_format_agent_status_prefix_covers_every_phase():
    """Check the public task clock behavior.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert set(AgentRunPhase) == {
        AgentRunPhase.RUNNING,
        AgentRunPhase.ATTN,
        AgentRunPhase.DONE,
        AgentRunPhase.DRAFT,
        AgentRunPhase.STOPPED,
        AgentRunPhase.RATE,
        AgentRunPhase.INTERRUPTED,
        AgentRunPhase.TRANSFERRED,
    }
    running = AgentRunStatus(
        phase=AgentRunPhase.RUNNING,
        last_activity_at=NOW - timedelta(minutes=1),
    )
    attn = AgentRunStatus(
        phase=AgentRunPhase.ATTN,
        last_activity_at=NOW - timedelta(hours=3),
    )
    done = AgentRunStatus(
        phase=AgentRunPhase.DONE,
        last_activity_at=NOW - timedelta(minutes=10),
    )
    draft = AgentRunStatus(
        phase=AgentRunPhase.DRAFT,
        last_activity_at=NOW - timedelta(seconds=20),
    )
    transferred = AgentRunStatus(
        phase=AgentRunPhase.TRANSFERRED,
        last_activity_at=NOW - timedelta(minutes=2),
    )
    assert format_agent_status_prefix(running, now=NOW) == "[--:-- — 1m ago] "
    assert format_agent_status_prefix(attn, now=NOW) == "[ATTN — 3h ago] "
    assert format_agent_status_prefix(done, now=NOW) == "[DONE — 10m ago] "
    assert format_agent_status_prefix(draft, now=NOW) == "[DRAFT — 20s ago] "
    assert format_agent_status_prefix(transferred, now=NOW) == "[TRANSFERRED — 2m ago] "
    assert format_agent_status_prefix(done, now=NOW, transferred=True) == (
        "[TRANSFERRED — 10m ago] "
    )
    print(None)


def test_update_tmux_pane_activity_detects_new_pane_text():
    state = TmuxPaneActivityState()
    first = update_tmux_pane_activity(
        {"acc-codex-demo"},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: "hello from agent\n",
        history_size_for=lambda _session: 10,
    )
    assert first == {}
    second = update_tmux_pane_activity(
        {"acc-codex-demo"},
        state=state,
        now=NOW + timedelta(seconds=4),
        capture_pane_tail=lambda _session: "hello from agent\nmore output\n",
        history_size_for=lambda _session: 11,
    )
    assert second["acc-codex-demo"] == NOW + timedelta(seconds=4)


def test_runner_records_live_model_changes_once_and_exposes_note_model():
    """A live pane model is persisted only when it first changes."""
    note_id = "model-note"
    registry = [
        {
            "id": "session-1",
            "kind": "codex",
            "tmux_name": "acc-codex-demo",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id,
            },
        }
    ]
    pane = {"value": "gpt-6-astra xhigh · ~/projects/demo · Context 80% left"}
    recorded: list[tuple[str, str]] = []

    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-demo"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        record_observed_model=lambda session, model: recorded.append((session, model)) or True,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW)
    runner.poll_once(now=NOW + timedelta(seconds=1))
    assert runner.get_live_model(note_id) == "gpt-6-astra"
    assert recorded == [("acc-codex-demo", "gpt-6-astra")]

    pane["value"] = "gpt-5.5 high · ~/projects/demo · Context 80% left"
    runner.poll_once(now=NOW + timedelta(seconds=2))
    assert runner.get_live_model(note_id) == "gpt-5.5"
    assert recorded == [
        ("acc-codex-demo", "gpt-6-astra"),
        ("acc-codex-demo", "gpt-5.5"),
    ]


def test_runner_records_openrouter_and_opencode_models_from_acc_session_names():
    records = []
    panes = {
        "acc-openrouter-demo": "tencent/hy3:free high · ~/projects/demo · Context 80% left",
        "acc-opencode-demo": "┃ Build · GLM-5.2 OpenCode Go · high",
    }
    registry = [
        {
            "id": "oa-1",
            "kind": "openrouter",
            "tmux_name": "acc-openrouter-demo",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "oa-note"},
        },
        {
            "id": "oca-1",
            "kind": "opencode",
            "tmux_name": "acc-opencode-demo",
            "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "oca-note"},
        },
    ]
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: list(panes),
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda session: panes[session],
        history_size_for=lambda _session: 1,
        record_observed_model=lambda session, model: records.append((session, model)) or True,
        logger=MagicMock(),
    )

    runner.poll_once(now=NOW)

    assert records == [
        ("acc-opencode-demo", "opencode-go/glm-5.2"),
        ("acc-openrouter-demo", "tencent/hy3:free"),
    ]
    assert runner.get_live_model("oa-note") == "tencent/hy3:free"
    assert runner.get_live_model("oca-note") == "opencode-go/glm-5.2"


def test_meaningful_pane_lines_excludes_agent_runtime_and_limit_chrome():
    """Idle CLI status repainting must not be treated as agent activity."""
    pane = """\
Implement the monitor fix\n
✻ Baked for 0s\n
◎ /goal active (2h)\n
• You have 1 usage limit reset available. Run /usage to use one.\n
• Working (1m 12s • esc to interrupt)\n
"""

    assert meaningful_pane_lines(pane) == ["Implement the monitor fix"]


def test_update_tmux_pane_activity_ignores_status_only_repaint():
    """Fable/Codex status counters must not reset last activity to ``0s``."""
    state = TmuxPaneActivityState()
    session = "acc-claude-idle"
    initial = "Implement the monitor fix\n✻ Baked for 0s\n◎ /goal active (2h)\n"
    repainted = "Implement the monitor fix\n✻ Baked for 1s\n◎ /goal active (2h)\n"

    first = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: initial,
        history_size_for=lambda _session: 10,
    )
    second = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=1),
        capture_pane_tail=lambda _session: repainted,
        # The status repaint appended a tmux history line. That counter must
        # never be allowed to claim real console activity by itself.
        history_size_for=lambda _session: 11,
    )

    assert first == {}
    assert second == {}


@pytest.mark.parametrize("percent,limit", [(25, "weekly"), (50, "5h")])
def test_codex_rate_limit_headsup_refreshes_note_agent_activity(percent, limit):
    """A fresh quota notice advances the linked agent activity clock."""
    state = TmuxPaneActivityState()
    session = "acc-codex-rename"
    initial = "Agent finished the requested edit\n› \n"
    notice = (
        f"⚠ Heads up, you have less than {percent}% of your {limit} limit left. "
        "Run /status for a breakdown."
    )

    def observe(pane, seconds):
        return update_tmux_pane_activity(
            {session},
            state=state,
            now=NOW + timedelta(seconds=seconds),
            capture_pane_tail=lambda _session: pane,
            history_size_for=lambda _session: 10 + seconds,
        )

    assert observe(initial, 0) == {}
    assert observe(f"Agent finished the requested edit\n{notice}\n› \n", 30) == {
        session: NOW + timedelta(seconds=30)
    }


# Grok's selected/unselected message rendering. Clicking a pane (or moving the
# selection with the keyboard) redraws the same text inside a box and swaps the
# footer legend. Nothing was written by the agent, so both captures must reduce
# to the identical meaningful content.
GROK_MESSAGE_UNSELECTED = (
    "Merged as eec9720 and the app was reloaded.\n"
    "\n"
    "• Clone progress on the bottom-right job panel\n"
    "◆ session_start  [hooks: 2]\n"
    "╭──────────────────────────────╮\n"
    "│ ❯                            │\n"
    "╰──────────────────────────────╯\n"
    "Shift+Tab:mode  │  Ctrl+x:shortcuts\n"
)
GROK_MESSAGE_SELECTED = (
    "┌────────────────────────────────────────────────┐\n"
    "│ Merged as eec9720 and the app was reloaded.    │\n"
    "│                                                │\n"
    "│ • Clone progress on the bottom-right job panel │\n"
    "└────────────────────────────────────────────────┘\n"
    "◆ session_start  [hooks: 2]█\n"
    "╭──────────────────────────────╮\n"
    "│ ❯                            │\n"
    "╰──────────────────────────────╯\n"
    "-:expand  │  Enter:open  │  Ctrl+x:shortcuts\n"
)


def test_meaningful_pane_lines_ignore_selection_border_chrome():
    """Selecting a rendered message must not change its meaningful content."""
    assert meaningful_pane_lines(GROK_MESSAGE_UNSELECTED) == meaningful_pane_lines(
        GROK_MESSAGE_SELECTED
    )
    # The text itself still survives normalization - this is not an "everything
    # is chrome" false pass.
    assert "Merged as eec9720 and the app was reloaded." in meaningful_pane_lines(
        GROK_MESSAGE_SELECTED
    )


def test_meaningful_pane_lines_drop_keybinding_legends():
    """Footer shortcut legends change with selection mode, so they are chrome."""
    assert meaningful_pane_lines("Real output\nShift+Tab:mode  │  Ctrl+x:shortcuts\n") == [
        "Real output"
    ]
    assert meaningful_pane_lines("Real output\n-:expand  │  Enter:open  │  Ctrl+x:shortcuts\n") == [
        "Real output"
    ]
    # A prose line that merely contains a colon is content, never a legend.
    assert meaningful_pane_lines("Note: the merge landed on master\n") == [
        "Note: the merge landed on master"
    ]


def test_update_tmux_pane_activity_ignores_selection_repaint():
    """Clicking a Grok pane must not flip a DONE agent back to RUNNING."""
    state = TmuxPaneActivityState()
    session = "acc-grok-selected"

    update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: GROK_MESSAGE_UNSELECTED,
        history_size_for=lambda _session: 10,
    )
    after_click = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=30),
        capture_pane_tail=lambda _session: GROK_MESSAGE_SELECTED,
        history_size_for=lambda _session: 10,
    )

    assert after_click == {}


def test_update_tmux_pane_activity_still_sees_real_output_after_selection():
    """Chrome filtering must not blind the detector to genuine new output."""
    state = TmuxPaneActivityState()
    session = "acc-grok-writing"
    # Real output lands above the input box, and the pane is selected while it
    # arrives - chrome filtering must still let the new sentence through.
    grew = GROK_MESSAGE_SELECTED.replace(
        "◆ session_start  [hooks: 2]█\n",
        "◆ session_start  [hooks: 2]█\nNow running the test suite.\n",
    )

    update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: GROK_MESSAGE_UNSELECTED,
        history_size_for=lambda _session: 10,
    )
    after_write = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=30),
        capture_pane_tail=lambda _session: grew,
        history_size_for=lambda _session: 11,
    )

    assert after_write == {session: NOW + timedelta(seconds=30)}


def test_project_handoffs_match_individual_agent_feature_key_sessions():
    """Same-project handoffs must keep each agent's pane activity separate."""
    project = "/home/mk/projects/demo"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(hours=2)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-alpha",
            "command": "claude 'alpha task'",
            "cwd": project,
        },
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(hours=1)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-beta",
            "command": "claude 'beta task'",
            "cwd": project,
        },
    ]
    registry = [
        {
            "kind": "claude",
            "project_path": project,
            "tmux_name": "acc-claude-alpha",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "launch-alpha"},
        },
        {
            "kind": "claude",
            "project_path": project,
            "tmux_name": "acc-claude-beta",
            "launch_env": {"CODEX_AGENT_FEATURE_KEY": "launch-beta"},
        },
    ]
    handoff_notes = [
        HandoffNote(
            note_id="note-alpha",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="alpha task",
        ),
        HandoffNote(
            note_id="note-beta",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="beta task",
        ),
    ]

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-claude-alpha", "acc-claude-beta"],
        registry=registry,
        handoff_notes=handoff_notes,
        tmux_writes={
            "acc-claude-alpha": NOW - timedelta(hours=3),
            "acc-claude-beta": NOW - timedelta(seconds=9),
        },
        now=NOW,
    )

    assert mapped["note-alpha"].last_activity_at == NOW - timedelta(hours=2)
    assert mapped["note-beta"].last_activity_at == NOW - timedelta(seconds=9)


def _apostrophe_bug_agents_and_notes():
    """Return the shape that leaked one agent's title onto foreign notes.

    One live agent in a project, three in-progress notes tagged with the same
    project: two carrying the identical prompt that launched it and one
    unrelated task. Every one of them used to correlate to that single run.
    """
    project = "/home/mk/projects/linux_configuration_setup"
    prompt = "Make that the console doesnt take ' at all"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=5)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-apostrophe",
            "token": "token-apostrophe",
            "command": f"claude '{prompt}'",
            "cwd": project,
        },
    ]
    notes = [
        HandoffNote(
            note_id="note-duplicate-old",
            notes_file="/tmp/notes.json",
            project_path=project,
            text=prompt,
        ),
        HandoffNote(
            note_id="note-duplicate-new",
            notes_file="/tmp/notes.json",
            project_path=project,
            text=prompt,
        ),
        HandoffNote(
            note_id="note-unrelated",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="Add background research and once condition is met",
        ),
    ]
    return project, agents, notes


def test_one_live_agent_is_never_claimed_by_several_notes():
    """Duplicate prompts must not all inherit the same run (title leak bug)."""
    _project, agents, notes = _apostrophe_bug_agents_and_notes()

    matched = active_handoff_agents_by_note_id(
        agents,
        notes,
        tmux_sessions={"acc-claude-apostrophe"},
        registry_tmux_by_note={},
    )

    assert matched == {}


def test_contested_handoff_claims_are_reported_for_logging():
    """The dropped ambiguity is observable instead of silently vanishing."""
    _project, agents, notes = _apostrophe_bug_agents_and_notes()

    contested = contested_handoff_note_ids(
        agents,
        notes,
        tmux_sessions={"acc-claude-apostrophe"},
        registry_tmux_by_note={},
    )

    assert list(contested) == ["token:token-apostrophe"]
    assert set(contested["token:token-apostrophe"]) == {
        "note-duplicate-old",
        "note-duplicate-new",
        "note-unrelated",
    }


def test_exact_prompt_claim_beats_a_project_only_claim_on_the_same_agent():
    """A weaker project-only correlation must not void the real owner."""
    project = "/home/mk/projects/demo"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=5)).isoformat(),
            "kind": "claude",
            "feature_key": "launch-alpha",
            "token": "token-alpha",
            "command": "claude 'alpha task'",
            "cwd": project,
        },
    ]
    notes = [
        HandoffNote(
            note_id="note-alpha",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="alpha task",
        ),
        HandoffNote(
            note_id="note-other",
            notes_file="/tmp/notes.json",
            project_path=project,
            text="a completely different task",
        ),
    ]

    matched = active_handoff_agents_by_note_id(
        agents,
        notes,
        tmux_sessions={"acc-claude-alpha"},
        registry_tmux_by_note={},
    )

    assert list(matched) == ["note-alpha"]
    assert (
        contested_handoff_note_ids(
            agents,
            notes,
            tmux_sessions={"acc-claude-alpha"},
            registry_tmux_by_note={},
        )
        == {}
    )


def test_contested_notes_get_no_agent_status_snapshot():
    """The status mapper inherits the same one-owner rule."""
    _project, agents, notes = _apostrophe_bug_agents_and_notes()

    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-claude-apostrophe"],
        registry=[],
        handoff_notes=notes,
        now=NOW,
    )

    assert mapped == {}


def test_handoff_notes_keep_the_persisted_note_text(tmp_path):
    """The live handoff builder supplies text for exact prompt correlation."""
    from src.notes.notes_store import NotesStore

    notes_file = tmp_path / "notes.json"
    notes_store = NotesStore(path=notes_file, collection="current_notes")
    in_progress_store = NotesStore(path=notes_file, collection="in_progress_notes")
    assert in_progress_store.add("monitor this exact prompt")

    handoffs = handoff_notes_from_stores(notes_store, in_progress_store)

    assert len(handoffs) == 1
    assert handoffs[0].text == "monitor this exact prompt"


def test_resolve_last_activity_at_prefers_tmux_pane_write():
    agent = {
        "active_started_at": (NOW - timedelta(hours=1)).isoformat(),
        "started_at": (NOW - timedelta(hours=2)).isoformat(),
    }
    tmux_write = NOW - timedelta(seconds=12)
    resolved = resolve_last_activity_at(agent, now=NOW, tmux_last_write_at=tmux_write)
    assert resolved == tmux_write


def test_resolve_tmux_session_for_agent_matches_registry_project_and_kind():
    agent = {
        "kind": "openrouter",
        "cwd": "/home/mk/projects/demo",
        "token": "openrouter-733441-1783633685-7303",
    }
    registry = [
        {
            "kind": "openrouter",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-openrouter-8206125e8f12",
            "last_opened_at": "2026-07-10T12:00:00+00:00",
        }
    ]
    session = resolve_tmux_session_for_agent(
        agent,
        registry,
        live_tmux={"acc-openrouter-8206125e8f12"},
    )
    assert session == "acc-openrouter-8206125e8f12"


def test_resolve_tmux_session_for_agent_refuses_ambiguous_project_fallback():
    """Reboot recovery must not choose one same-project instance by recency."""
    agent = {
        "kind": "codex",
        "cwd": "/home/mk/projects/demo",
    }
    registry = [
        {
            "kind": "codex",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-codex-first",
            "last_opened_at": "2026-07-10T12:00:00+00:00",
        },
        {
            "kind": "codex",
            "project_path": "/home/mk/projects/demo",
            "tmux_name": "acc-codex-second",
            "last_opened_at": "2026-07-10T13:00:00+00:00",
        },
    ]

    assert resolve_tmux_session_for_agent(
        agent,
        registry,
        live_tmux={"acc-codex-first", "acc-codex-second"},
    ) is None


def test_map_tracker_agents_uses_tmux_pane_write_for_last_activity():
    agents = [
        {
            "phrase_automation_note_id": "n-tmux",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(hours=1)).isoformat(),
            "kind": "codex",
            "token": "codex-run",
            "cwd": "/proj/demo",
        }
    ]
    registry = [
        {
            "kind": "codex",
            "project_path": "/proj/demo",
            "tmux_name": "acc-codex-demo",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "n-tmux",
            },
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-demo"],
        registry=registry,
        tmux_writes={"acc-codex-demo": NOW - timedelta(seconds=4)},
        now=NOW,
    )
    prefix = format_agent_status_prefix(mapped["n-tmux"], now=NOW)
    assert prefix == "[1:00:00 — 4s ago] "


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


def test_agent_phase_badge_colors_green_yellow_red():
    """Keep public badge colors consistent across blocked and live phases.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert AGENT_PHASE_BADGE_COLORS["RUNNING"] == "e6c200"
    assert AGENT_PHASE_BADGE_COLORS["DONE"] == "22c55e"
    assert AGENT_PHASE_BADGE_COLORS["DRAFT"] == "84c32f"
    assert AGENT_PHASE_BADGE_COLORS["STOPPED"] == "ef4444"
    assert AGENT_PHASE_BADGE_COLORS["INTERRUPTED"] == "ef4444"
    running_badge = build_agent_badge("RUNNING — 2s ago", "RUNNING")
    done_badge = build_agent_badge("DONE — 12s ago", "DONE")
    draft_badge = build_agent_badge("DRAFT — 5s ago", "DRAFT")
    stopped_badge = build_agent_badge("STOPPED — 1m ago", "STOPPED")
    interrupted_badge = build_agent_badge("INTERRUPTED — 3s ago", "INTERRUPTED")
    assert "e6c200" in running_badge
    assert "22c55e" in done_badge
    assert "84c32f" in draft_badge
    assert "ef4444" in stopped_badge
    assert "ef4444" in interrupted_badge

    print(None)

def _hex_rgb(hex_color: str) -> tuple[int, int, int]:
    return (
        int(hex_color[0:2], 16),
        int(hex_color[2:4], 16),
        int(hex_color[4:6], 16),
    )


def test_draft_phase_color_is_between_running_yellow_and_done_green():
    """DRAFT sits on the yellow→green axis between RUNNING and DONE."""
    running = _hex_rgb(AGENT_PHASE_BADGE_COLORS["RUNNING"])
    done = _hex_rgb(AGENT_PHASE_BADGE_COLORS["DONE"])
    draft = _hex_rgb(AGENT_PHASE_BADGE_COLORS["DRAFT"])
    # Red channel: yellow (high) → green (low); draft is strictly between.
    assert done[0] < draft[0] < running[0]
    # Green channel stays in the bright band shared by both endpoints.
    assert min(running[1], done[1]) - 5 <= draft[1] <= max(running[1], done[1]) + 5
    outline = resolve_outline_color(project_color=(10, 20, 30), phase="DRAFT")
    assert outline.hex_rgb == AGENT_PHASE_BADGE_COLORS["DRAFT"]
    assert outline.source == "phase"


def test_live_text_box_draft_detection_covers_cli_prompt_markers():
    """Codex/Grok ›, Claude ❯, and plain > all feed the same draft helper."""
    assert live_text_box_has_draft("assistant output\n› \n  gpt · Context 10% left") is False
    assert live_text_box_has_draft("›   \n") is False
    assert live_text_box_has_draft("› hello\n  gpt · Context 10% left") is True
    assert live_text_box_draft_text("› hello\n") == "hello"
    assert live_text_box_has_draft("❯ draft text\n") is True
    assert live_text_box_draft_text("❯ draft text\n") == "draft text"
    assert live_text_box_has_draft("> plain draft\n") is True
    multi = (
        "prior output\n"
        "› line one of draft\n"
        "  line two continues\n"
        "\n"
        "  gpt-6-astra high · Context 43% left\n"
    )
    assert live_text_box_has_draft(multi) is True
    assert "line one of draft" in live_text_box_draft_text(multi)
    assert "line two continues" in live_text_box_draft_text(multi)
    # Historical submitted prompt is not the live box.
    history = (
        "› old submitted prompt\n"
        "• Agent replied here.\n"
        "› \n"
        "  gpt · Context 10% left\n"
    )
    assert live_text_box_has_draft(history) is False
    assert live_text_box_has_draft("• Working (1m 12s • esc to interrupt)\n") is False


def test_live_text_box_draft_detection_real_claude_and_grok_chrome():
    """Empty Claude NBSP prompts stay empty; Grok boxed ``│ ❯`` is a live box."""
    claude_empty = (
        "prior assistant text\n"
        "────────────────────────────────────────────────\n"
        "❯\xa0\n"
        "────────────────────────────────────────────────\n"
        "  Opus 5 (1M context) · medium | 370.9k/1.0M (37%) | +310/-41 | $28.46\n"
        "  ⏵⏵ bypass permissions on (shift+tab to cycle) · ← for agents\n"
    )
    assert live_text_box_has_draft(claude_empty) is False
    assert live_text_box_draft_text(claude_empty) == ""

    claude_draft = (
        "prior assistant text\n"
        "────────────────────────────────────────────────\n"
        "❯\xa0asd\n"
        "────────────────────────────────────────────────\n"
        "  Fable 5 · medium | 61.5k/1.0M (6%) | +0/-0 | $0.00\n"
        "  ⏵⏵ bypass permissions on (shift+tab to cycle)\n"
    )
    assert live_text_box_has_draft(claude_draft) is True
    assert live_text_box_draft_text(claude_draft) == "asd"

    grok_draft = (
        "    ⠋ Working on a task… 3.1s\n"
        "  ╭──────────────────────────────────────────────╮\n"
        "  │ ❯ rerun the failing test                      │\n"
        "  ╰──────────────── Weekly limit left: 5% · Grok 4.5 (high) · always-approve ─╯\n"
        "  →:expand  │  Ctrl+e:expand thinking  │  Ctrl+c:cancel\n"
    )
    assert live_text_box_has_draft(grok_draft) is True
    assert live_text_box_draft_text(grok_draft) == "rerun the failing test"


def test_grok_labelled_box_border_is_not_draft_text():
    """Grok's bottom border carries a model label but is chrome, not a draft.

    Regression: an idle Grok pane reported ``DRAFT`` because the closing
    ``╰── Grok 4.5 (high) · always-approve ─╯`` border did not match any
    keyword-based chrome pattern and was read as text-box content.
    """
    grok_empty = (
        "  I did not commit (not requested). Say if you want a commit or merge.\n"
        "\n"
        "  Worked for 2m53s                                        stop  [hooks: 1]\n"
        "                                                                        ▊\n"
        "\n"
        "  ╭──────────────────────────────────────────────────────────╮\n"
        "  │ ❯                                                        │\n"
        "  ╰───────────────────── Grok 4.5 (high) · always-approve ─╯\n"
        "\n"
        "  Shift+Tab:mode  │  Ctrl+x:shortcuts\n"
    )
    assert live_text_box_draft_text(grok_empty) == ""
    assert live_text_box_has_draft(grok_empty) is False

    # A real draft inside the same boxed layout is still detected.
    grok_typed = grok_empty.replace("│ ❯   ", "│ ❯ hello there   ")
    assert live_text_box_has_draft(grok_typed) is True
    assert live_text_box_draft_text(grok_typed) == "hello there"


def test_grok_ghost_placeholder_is_not_a_draft():
    """Grok's ``Build anything`` hint in an *empty* box must not read as draft.

    Regression: idle Grok panes reported ``DRAFT`` forever because the CLI
    paints a placeholder inside the empty input box. ``capture-pane -p`` drops
    colour, so the hint looked like typed text. The dim SGR foreground is the
    only signal that separates the two.
    """
    dim, border, bright, reset = "\x1b[38;5;239m", "\x1b[38;5;236m", "\x1b[38;5;247m", "\x1b[39m"

    def pane(body: str) -> str:
        return (
            "  Worked for 2m53s\n"
            f"  {border}╭────────────────────────────╮{reset}\n"
            f"  {border}│{reset} {dim}❯ {reset}{body}{border} │{reset}\n"
            f"  {border}╰──── Grok 4.5 (high) ─╯{reset}\n"
        )

    # Ghost text: dim foreground -> blanked, box reads empty.
    ghost = strip_pane_styling(pane(f"{dim}Build anything{reset}"))
    assert live_text_box_has_draft(ghost) is False
    assert live_text_box_draft_text(ghost) == ""
    # Chrome must survive blanking, or border detection breaks.
    assert "╭────────────────────────────╮" in ghost
    assert "❯" in ghost

    # Real typing: bright foreground -> preserved.
    typed = strip_pane_styling(pane(f"{bright}fix the parser{reset}"))
    assert live_text_box_has_draft(typed) is True
    assert live_text_box_draft_text(typed) == "fix the parser"

    # Styling removal is otherwise lossless (trailing spaces excepted).
    assert strip_pane_styling(f"{bright}plain line{reset}\n") == "plain line\n"

    # Colour-free captures fall back to the known hint list.
    assert live_text_box_has_draft("  │ ❯ Build anything   │\n") is False


def test_strip_live_text_box_draft_normalizes_empty_and_typed_boxes():
    empty = "output\n› \n  gpt · Context 10% left\n"
    typed = "output\n› hello world\n  gpt · Context 10% left\n"
    assert strip_live_text_box_draft(empty) == strip_live_text_box_draft(typed)
    assert pane_write_fingerprint(history_size=1, pane_text=empty) == pane_write_fingerprint(
        history_size=1, pane_text=typed
    )


def test_update_tmux_pane_activity_ignores_text_box_draft_typing():
    """Typing into the agent input box must not report a pane write."""
    state = TmuxPaneActivityState()
    session = "acc-codex-draft"
    empty = "Implement the monitor fix\n› \n  gpt · Context 80% left\n"
    typed = "Implement the monitor fix\n› hello there\n  gpt · Context 80% left\n"
    first = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW,
        capture_pane_tail=lambda _session: empty,
        history_size_for=lambda _session: 10,
    )
    second = update_tmux_pane_activity(
        {session},
        state=state,
        now=NOW + timedelta(seconds=2),
        capture_pane_tail=lambda _session: typed,
        history_size_for=lambda _session: 10,
    )
    assert first == {}
    assert second == {}


def test_map_tracker_agents_empty_text_box_idle_reports_done():
    agents = [
        {
            "phrase_automation_note_id": "empty-box",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=8)).isoformat(),
            "tmux_name": "acc-codex-empty",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-empty"],
        pane_texts={
            "acc-codex-empty": "Prior output\n› \n  gpt · Context 50% left\n"
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["empty-box"].phase == AgentRunPhase.DONE


def test_map_tracker_agents_nonempty_text_box_idle_reports_draft():
    agents = [
        {
            "phrase_automation_note_id": "draft-box",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=8)).isoformat(),
            "tmux_name": "acc-codex-draft",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-draft"],
        pane_texts={
            "acc-codex-draft": "Prior output\n› please fix the outline\n  gpt · Context 50% left\n"
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["draft-box"].phase == AgentRunPhase.DRAFT
    prefix = format_agent_status_prefix(mapped["draft-box"], now=NOW)
    assert prefix.startswith("[DRAFT — ")


def test_map_tracker_agents_draft_for_claude_and_plain_prompt_markers():
    for note_id, session, pane in (
        (
            "claude-draft",
            "acc-claude-draft",
            "Done.\n❯ continue with the plan\n",
        ),
        (
            "plain-draft",
            "acc-shell-draft",
            "shell ready\n> typed command\n",
        ),
    ):
        agents = [
            {
                "phrase_automation_note_id": note_id,
                "active_turn": True,
                "active_started_at": (NOW - timedelta(seconds=10)).isoformat(),
                "tmux_name": session,
                "kind": "claude",
            }
        ]
        mapped = map_tracker_agents_to_note_statuses(
            agents,
            tmux_sessions=[session],
            pane_texts={session: pane},
            now=NOW,
            idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        )
        assert mapped[note_id].phase == AgentRunPhase.DRAFT, note_id


def test_map_tracker_agents_fresh_agent_output_stays_running_despite_draft():
    """Genuine pane activity wins over a non-empty draft box."""
    agents = [
        {
            "phrase_automation_note_id": "running-draft",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=2)).isoformat(),
            "tmux_name": "acc-codex-run",
            "kind": "codex",
        }
    ]
    # Write must be inside the short idle window to count as fresh activity.
    fresh = NOW - timedelta(seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS / 2)
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-run"],
        tmux_writes={"acc-codex-run": fresh},
        pane_texts={
            "acc-codex-run": "• Working (12s)\n› leftover draft\n"
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["running-draft"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_stale_pane_write_with_draft_reports_draft():
    """Stale tmux writes must not force RUNNING when the user is only typing.

    Live sessions almost always have a historical pane_write_at from earlier
    agent output. Typing into the text box must still resolve to DRAFT once
    genuine activity is older than the short idle threshold.
    """
    agents = [
        {
            "phrase_automation_note_id": "stale-write-draft",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-stale-draft",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-stale-draft"],
        tmux_writes={"acc-codex-stale-draft": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-stale-draft": (
                "Prior agent output\n"
                "› hello from the text box\n"
                "  gpt · Context 40% left\n"
            )
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    assert mapped["stale-write-draft"].phase == AgentRunPhase.DRAFT


def test_map_tracker_agents_stale_pane_write_empty_box_reports_done():
    """Stale write + empty box + active_turn past short idle → DONE, not RUNNING."""
    agents = [
        {
            "phrase_automation_note_id": "stale-write-empty",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-stale-empty",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-stale-empty"],
        tmux_writes={"acc-codex-stale-empty": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-stale-empty": (
                "Prior agent output\n"
                "› \n"
                "  gpt · Context 40% left\n"
            )
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    # Empty box while idle: DONE. (Thinking-quietly without a draft still
    # stays RUNNING — covered by active_turn_ignores_inactivity_timeout.)
    # With an explicit empty live prompt the session is waiting on the user.
    assert mapped["stale-write-empty"].phase == AgentRunPhase.DONE


def test_map_tracker_agents_stale_write_thinking_without_prompt_stays_running():
    """Active turn with no live prompt (mid-think) keeps RUNNING despite stale write."""
    agents = [
        {
            "phrase_automation_note_id": "thinking-no-prompt",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-codex-thinking",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-thinking"],
        tmux_writes={"acc-codex-thinking": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-codex-thinking": "• Working (3m 12s • esc to interrupt)\n"
        },
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
        inactive_done_seconds=120,
    )
    assert mapped["thinking-no-prompt"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_inactive_grace_with_draft_reports_draft():
    """Within inactive grace, a non-empty draft still shows DRAFT not RUNNING."""
    agents = [
        {
            "phrase_automation_note_id": "grace-draft",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-grace-draft",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-grace-draft"],
        tmux_writes={"acc-grok-grace-draft": NOW - timedelta(seconds=30)},
        pane_texts={
            "acc-grok-grace-draft": "Last line\n› typing during grace\n"
        },
        inactive_done_seconds=120,
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["grace-draft"].phase == AgentRunPhase.DRAFT


def test_map_tracker_agents_blocked_phases_override_draft_text_box():
    interrupted_agents = [
        {
            "phrase_automation_note_id": "int-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-int-draft",
            "kind": "grok",
            "run_phase": "INTERRUPTED",
        }
    ]
    interrupted_pane = (
        "■ Conversation interrupted - tell the model what to do differently.\n"
        "› some draft\n"
        "  gpt · Context 10% left\n"
    )
    mapped_int = map_tracker_agents_to_note_statuses(
        interrupted_agents,
        tmux_sessions=["acc-grok-int-draft"],
        pane_texts={"acc-grok-int-draft": interrupted_pane},
        now=NOW,
    )
    assert mapped_int["int-draft"].phase == AgentRunPhase.INTERRUPTED

    stopped_agents = [
        {
            "phrase_automation_note_id": "stop-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-stop-draft",
            "kind": "grok",
            "run_phase": "STOPPED",
        }
    ]
    mapped_stop = map_tracker_agents_to_note_statuses(
        stopped_agents,
        tmux_sessions=["acc-grok-stop-draft"],
        pane_texts={"acc-grok-stop-draft": "› draft while stopped\n"},
        now=NOW,
    )
    assert mapped_stop["stop-draft"].phase == AgentRunPhase.STOPPED

    attn_agents = [
        {
            "phrase_automation_note_id": "attn-draft",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-codex-attn-draft",
            "kind": "codex",
        }
    ]
    mapped_attn = map_tracker_agents_to_note_statuses(
        attn_agents,
        tmux_sessions=["acc-codex-attn-draft"],
        attention_pulse_at={"attn-draft": NOW - timedelta(seconds=5)},
        pane_texts={"acc-codex-attn-draft": "› draft during attn\n"},
        now=NOW,
    )
    assert mapped_attn["attn-draft"].phase == AgentRunPhase.ATTN


def test_map_tracker_agents_inactive_shell_draft_reports_draft_not_running():
    """Ended-turn live shell with only a draft box is DRAFT after idle grace."""
    agents = [
        {
            "phrase_automation_note_id": "idle-draft",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-idle-draft",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-idle-draft"],
        tmux_writes={"acc-grok-idle-draft": NOW - timedelta(minutes=3)},
        pane_texts={
            "acc-grok-idle-draft": "Last agent line\n› next idea\n  gpt · Context 20% left\n"
        },
        inactive_done_seconds=120,
        now=NOW,
    )
    assert mapped["idle-draft"].phase == AgentRunPhase.DRAFT


def test_map_tracker_agents_idle_alive_run_reports_done():
    agents = [
        {
            "phrase_automation_note_id": "idle-note",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=8)).isoformat(),
            "tmux_name": "acc-codex-idle",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-idle"],
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["idle-note"].phase == AgentRunPhase.DONE


def test_map_tracker_agents_fresh_pane_write_reports_running():
    agents = [
        {
            "phrase_automation_note_id": "fresh-note",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=2)).isoformat(),
            "tmux_name": "acc-codex-fresh",
            "kind": "codex",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-fresh"],
        tmux_writes={"acc-codex-fresh": NOW - timedelta(seconds=2)},
        now=NOW,
    )
    assert mapped["fresh-note"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_acc_interrupted_phase_reports_interrupted():
    agents = [
        {
            "phrase_automation_note_id": "interrupted-note",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-interrupted",
            "kind": "grok",
            "run_phase": "INTERRUPTED",
            "stopped_reason": "Conversation interrupted - tell the model what to do differently.",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-interrupted"],
        tmux_writes={"acc-grok-interrupted": NOW},
        now=NOW,
    )
    assert mapped["interrupted-note"].phase == AgentRunPhase.INTERRUPTED


def test_map_tracker_agents_interrupted_pane_fallback_reports_interrupted():
    agents = [
        {
            "phrase_automation_note_id": "pane-interrupted",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-pane-int",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-pane-int"],
        pane_texts={
            "acc-grok-pane-int": (
                "Conversation interrupted - tell the model what to do differently. "
                "Something went wrong? Hit `/feedback` to report the issue."
            )
        },
        now=NOW,
    )
    assert mapped["pane-interrupted"].phase == AgentRunPhase.INTERRUPTED


def test_interrupted_pane_message_matches_banner_immediately_before_text_box():
    from src.agent_monitor.stale_pane import interrupted_pane_message

    banner = (
        "■ Conversation interrupted - tell the model what to do differently. "
        "Something went wrong? Hit `/feedback` to report the issue."
    )
    pane = f"{banner}\n\n\n› \n\n  gpt-6-astra high · Context 43% left"
    assert interrupted_pane_message(pane) == banner


def test_interrupted_pane_message_ignores_historical_banner_above_newer_content():
    from src.agent_monitor.stale_pane import interrupted_pane_message

    pane = (
        "■ Conversation interrupted - tell the model what to do differently. "
        "Something went wrong? Hit `/feedback` to report the issue.\n"
        "\n"
        "› continue\n"
        "\n"
        "• Continuing the Git verification now.\n"
        "\n"
        "• You have 2 usage limit resets available. Run /usage to use one.\n"
        "\n"
        "› Implement {feature}\n"
        "\n"
        "  gpt-6-astra high · Context 43% left\n"
    )
    assert interrupted_pane_message(pane) is None


def test_interrupted_pane_message_ignores_banner_once_assistant_resumes_after_continue():
    from src.agent_monitor.stale_pane import interrupted_pane_message

    # Mid-turn after continue: no fresh empty prompt yet, only assistant output.
    pane = (
        "■ Conversation interrupted - tell the model what to do differently.\n"
        "\n"
        "› continue\n"
        "\n"
        "• Continuing the Git verification now. No commit had started.\n"
    )
    assert interrupted_pane_message(pane) is None


def test_interrupted_pane_message_skips_usage_notice_between_banner_and_prompt():
    from src.agent_monitor.stale_pane import interrupted_pane_message

    banner = (
        "■ Conversation interrupted - tell the model what to do differently. "
        "Something went wrong? Hit `/feedback` to report the issue."
    )
    pane = (
        f"{banner}\n"
        "\n"
        "• You have 2 usage limit resets available. Run /usage to use one.\n"
        "\n"
        "› \n"
    )
    assert interrupted_pane_message(pane) == banner


def test_map_tracker_agents_historical_interrupted_pane_does_not_report_interrupted():
    agents = [
        {
            "phrase_automation_note_id": "recovered-note",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-codex-recovered",
            "kind": "codex",
            "run_phase": "INTERRUPTED",
            "stopped_reason": "Conversation interrupted - tell the model what to do differently.",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-codex-recovered"],
        tmux_writes={"acc-codex-recovered": NOW},
        pane_texts={
            "acc-codex-recovered": (
                "■ Conversation interrupted - tell the model what to do differently.\n"
                "\n"
                "› continue\n"
                "\n"
                "• Continuing the work now.\n"
                "\n"
                "› \n"
            )
        },
        now=NOW,
    )
    assert mapped["recovered-note"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_acc_stopped_phase_reports_stopped():
    agents = [
        {
            "phrase_automation_note_id": "stopped-note",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-stopped",
            "kind": "grok",
            "run_phase": "STOPPED",
            "stopped_reason": "Selected model is at capacity",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-stopped"],
        tmux_writes={"acc-grok-stopped": NOW},
        now=NOW,
    )
    assert mapped["stopped-note"].phase == AgentRunPhase.STOPPED


def test_stale_pane_message_ignores_chat_bullet_reason_lines():
    from src.agent_monitor.stale_pane import stale_pane_message

    assert stale_pane_message("• Reason: ❯ 1. Stop and wait for limit to reset") is None


def test_stale_pane_message_ignores_numbered_test_excerpt_lines():
    from src.agent_monitor.stale_pane import stale_pane_message

    assert stale_pane_message('19          "Please stop and wait for limit to reset now"') is None


def test_stale_pane_message_ignores_long_prompt_lines_that_quote_phrases():
    from src.agent_monitor.stale_pane import stale_pane_message

    long_prompt = (
        "Fix stale like \"Selected model is at capacity\", or "
        "\"stop and wait for limit to reset\". we should make it STOPPED "
        + ("x" * 200)
    )
    assert stale_pane_message(long_prompt) is None


def test_map_tracker_agents_stale_pane_fallback_reports_stopped():
    agents = [
        {
            "phrase_automation_note_id": "pane-stopped",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "tmux_name": "acc-grok-pane",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-pane"],
        pane_texts={
            "acc-grok-pane": "Selected model is at capacity. Stop and wait for limit to reset."
        },
        now=NOW,
    )
    assert mapped["pane-stopped"].phase == AgentRunPhase.STOPPED


def test_map_tracker_agents_stopped_precedence_over_idle_done():
    agents = [
        {
            "phrase_automation_note_id": "blocked-idle",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=5)).isoformat(),
            "tmux_name": "acc-grok-blocked",
            "kind": "grok",
            "run_phase": "STOPPED",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-blocked"],
        now=NOW,
    )
    assert mapped["blocked-idle"].phase == AgentRunPhase.STOPPED


def test_map_tracker_agents_running_with_recent_activity_within_idle_window():
    """Active turn with last activity inside the short idle window is RUNNING.

    Parameters: none.
    Returns: None.
    """
    # Floor elapsed display to whole seconds ("0s ago") while staying inside
    # the near-instant idle threshold.
    print("parameters=none")
    activity_at = NOW - timedelta(seconds=0.4)
    agents = [
        {
            "phrase_automation_note_id": "n1",
            "phrase_automation_notes_file": "/tmp/n.json",
            "active_turn": True,
            "active_started_at": activity_at.isoformat(),
            "kind": "codex",
            "token": "codex-run",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=[],
        now=NOW,
        idle_done_threshold_seconds=DEFAULT_IDLE_DONE_THRESHOLD_SECONDS,
    )
    assert mapped["n1"].phase == AgentRunPhase.RUNNING
    prefix = format_agent_status_prefix(mapped["n1"], now=NOW)
    assert prefix == "[--:-- — 0s ago] "
    print(None)


def test_map_tracker_agents_attention_overrides_running():
    agents = [
        {
            "phrase_automation_note_id": "n2",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "kind": "claude",
            "token": "claude-run",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        attention_note_ids={"n2"},
        now=NOW,
    )
    assert mapped["n2"].phase == AgentRunPhase.ATTN


def test_map_tracker_agents_reprompt_refreshes_last_activity():
    first_started = NOW - timedelta(hours=2)
    reprompted = NOW - timedelta(seconds=30)
    agent = {
        "phrase_automation_note_id": "n3",
        "started_at": first_started.isoformat(),
        "active_started_at": reprompted.isoformat(),
        "active_turn": True,
        "kind": "grok",
    }
    last_activity = resolve_last_activity_at(agent, now=NOW)
    assert last_activity == reprompted
    mapped = map_tracker_agents_to_note_statuses([agent], now=NOW)
    prefix = format_agent_status_prefix(mapped["n3"], now=NOW)
    assert "30s ago" in prefix


def test_map_tracker_agents_project_path_fallback_without_handoff_env():
    """In-progress notes correlate to live agents by tagged project path."""
    project = "/home/mk/projects/linux_taskbar_agentic_coding_cli_status_bar"
    agents = [
        {
            "active_turn": True,
            "active_started_at": (NOW - timedelta(seconds=8)).isoformat(),
            "kind": "openrouter",
            "token": "openrouter-733441",
            "cwd": project,
        }
    ]
    handoff_notes = [
        HandoffNote(
            note_id="9186dcdd-f56e-4432-bd9c-f5dc3cb09932",
            notes_file="/tmp/notes.json",
            project_path=project,
        )
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=[],
        handoff_notes=handoff_notes,
        now=NOW,
    )
    assert mapped["9186dcdd-f56e-4432-bd9c-f5dc3cb09932"].phase == AgentRunPhase.DONE
    prefix = format_agent_status_prefix(
        mapped["9186dcdd-f56e-4432-bd9c-f5dc3cb09932"],
        now=NOW,
    )
    assert prefix == "[DONE — 8s ago] "


def test_map_tracker_agents_registry_tmux_fallback_for_codex_instance():
    registry = [
        {
            "id": "session-abc",
            "kind": "codex",
            "tmux_name": "acc-codex-sessionabc",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "n4",
                "PHRASE_AUTOMATION_NOTES_FILE": "/tmp/n.json",
            },
            "started_at": (NOW - timedelta(seconds=3)).isoformat(),
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        [],
        tmux_sessions=["acc-codex-sessionabc"],
        registry=registry,
        now=NOW,
    )
    assert mapped["n4"].phase == AgentRunPhase.RUNNING
    assert mapped["n4"].kind == "codex"


def test_map_tracker_agents_multi_kind_concurrent():
    agents = [
        {
            "phrase_automation_note_id": "codex-note",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "kind": "codex",
            "token": "t1",
        },
        {
            "phrase_automation_note_id": "cline-note",
            "active_turn": True,
            "active_started_at": NOW.isoformat(),
            "kind": "cline",
            "token": "t2",
        },
    ]
    mapped = map_tracker_agents_to_note_statuses(agents, now=NOW)
    assert set(mapped) == {"codex-note", "cline-note"}


def test_attention_event_classification_borrowed_from_tts_taxonomy():
    assert is_idle_claude_notification("Notification", "Agent waiting for your input")
    assert not is_claude_attention_event("Notification", "Agent waiting for your input")
    assert is_claude_attention_event("PermissionRequest", "")
    assert is_grok_attention_event("approval_required")
    assert classify_attention_payload(
        {"hookName": "tool_call", "tool_call": {"name": "ask_question"}}
    )
    assert classify_attention_payload({"hook_event_name": "PermissionRequest"})


def test_notify_log_permission_request_records_attention_via_classifier(
    tmp_path, pulses_path
):
    """Production path: notify.log → classify_attention_payload → ATTN pulse."""
    log_path = tmp_path / "notify.log"
    stamp = NOW.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    log_path.write_text(
        f"{stamp} INFO [tts_announcements] [notify] "
        "Claude event=PermissionRequest project=demo cwd=/proj/demo\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "attn-note",
            "cwd": "/proj/demo",
            "token": "tok-1",
            "kind": "claude",
        }
    ]
    tail = NotifyLogTailState()
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    payload = payload_from_notify_log_line(log_path.read_text(encoding="utf-8").strip())
    assert classify_attention_payload(payload)
    assert "attn-note" in active_attention_note_ids(now=NOW, pulses_path=pulses_path)


def test_cline_tool_call_log_line_alone_is_not_attention():
    """Incomplete notify.log payload must not classify until clarify pairs."""
    payload = payload_from_notify_log_line(
        "[notify] Cline event=tool_call project=demo"
    )
    assert payload == {"hookName": "tool_call", "project": "demo"}
    assert not classify_attention_payload(payload)
    completed = synthesize_cline_clarify_payload(payload)
    assert classify_attention_payload(completed)


def test_notify_log_cline_tool_call_clarify_records_attention_across_polls(
    tmp_path, pulses_path
):
    """Cline tool_call in poll N + clarify in poll N+1 must record ATTN."""
    log_path = tmp_path / "notify.log"
    stamp = NOW.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    log_path.write_text(
        f"{stamp} INFO [tts_announcements] [notify] "
        "Cline event=tool_call project=demo\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "cline-note",
            "project_name": "demo",
            "project_path": "/home/mk/projects/demo",
            "token": "cline-1",
            "kind": "cline",
        }
    ]
    tail = NotifyLogTailState()
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "cline-note" not in active_attention_note_ids(now=NOW, pulses_path=pulses_path)
    assert str(log_path) in tail.pending_by_path

    with log_path.open("a", encoding="utf-8") as handle:
        next_stamp = (NOW + timedelta(seconds=1)).astimezone().strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        handle.write(
            f"{next_stamp} DEBUG [tts_announcements] [notify] "
            "tracker ok for args ['clarify']\n"
        )
    ingest_attention_from_notify_logs(
        agents,
        state=tail,
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "cline-note" in active_attention_note_ids(now=NOW, pulses_path=pulses_path)
    assert str(log_path) not in tail.pending_by_path


def test_old_notify_log_events_do_not_become_fresh_attention_on_restart(
    tmp_path, pulses_path
):
    """Replaying an old log must not make finished notes orange at poll time."""
    log_path = tmp_path / "notify.log"
    old_at = NOW - timedelta(days=22)
    log_path.write_text(
        f"{old_at.astimezone().strftime('%Y-%m-%d %H:%M:%S')} INFO "
        "[tts_announcements] [notify] Claude event=PermissionRequest "
        "project=demo cwd=/proj/demo\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "finished-note",
            "cwd": "/proj/demo",
            "token": "tok-1",
            "kind": "claude",
        }
    ]
    tail = NotifyLogTailState()
    ingest_attention_from_notify_logs(
        agents, state=tail, now=NOW, log_paths=[log_path], pulses_path=pulses_path
    )
    assert "finished-note" not in active_attention_note_ids(
        now=NOW, pulses_path=pulses_path
    )

    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            f"{NOW.astimezone().strftime('%Y-%m-%d %H:%M:%S')} INFO "
            "[tts_announcements] [notify] Claude event=PermissionRequest "
            "project=demo cwd=/proj/demo\n"
        )
    ingest_attention_from_notify_logs(
        agents, state=tail, now=NOW, log_paths=[log_path], pulses_path=pulses_path
    )
    assert "finished-note" in active_attention_note_ids(
        now=NOW, pulses_path=pulses_path
    )


def test_notify_log_idle_notification_does_not_record_attention(tmp_path, pulses_path):
    log_path = tmp_path / "notify.log"
    log_path.write_text(
        "2026-07-10 12:00:00 DEBUG [tts_announcements] [notify] "
        "skip clarify for idle notification: 'Claude is waiting for your input'\n",
        encoding="utf-8",
    )
    agents = [
        {
            "phrase_automation_note_id": "idle-note",
            "cwd": "/proj/demo",
            "token": "tok-1",
        }
    ]
    ingest_attention_from_notify_logs(
        agents,
        state=NotifyLogTailState(),
        now=NOW,
        log_paths=[log_path],
        pulses_path=pulses_path,
    )
    assert "idle-note" not in active_attention_note_ids(now=NOW, pulses_path=pulses_path)


def test_attention_pulses_ttl(pulses_path):
    record_attention_pulse(
        "pulse-note",
        at=NOW - timedelta(seconds=10),
        pulses_path=pulses_path,
    )
    assert "pulse-note" in active_attention_note_ids(
        now=NOW, ttl_seconds=120, pulses_path=pulses_path
    )
    assert "pulse-note" not in active_attention_note_ids(
        now=NOW, ttl_seconds=5, pulses_path=pulses_path
    )


def test_list_acc_tmux_sessions_filters_prefix():
    names = list_acc_tmux_sessions(lambda: ["phrase_automation", "acc-codex-abc", "shell"])
    assert names == ["acc-codex-abc"]


def test_runner_does_not_infer_completion_when_linked_console_disappears(tmp_path):
    """A vanished console must not complete, forward, or otherwise mutate a task."""
    from src.notes.notes_store import NotesStore

    notes_file = tmp_path / "notes.json"
    in_progress_store = NotesStore(path=notes_file, collection="in_progress_notes")
    in_progress_store.add("task")
    note_id = in_progress_store.read_entries_sorted()[0].id
    started = {
        "agents": {
            "run-1": {
                "token": "run-1",
                "kind": "codex",
                "phrase_automation_note_id": note_id,
                "phrase_automation_notes_file": str(notes_file),
                "active_turn": True,
                "active_started_at": NOW.isoformat(),
            }
        }
    }
    state_reads = [started, {"agents": {}}]
    changes: list[int] = []

    def read_state():
        return state_reads.pop(0) if state_reads else {"agents": {}}

    runner = AgentMonitorRunner(
        on_change=lambda: changes.append(1),
        list_tmux_sessions=lambda: [],
        read_state=read_state,
        read_registry=lambda: [],
        logger=MagicMock(),
    )
    runner.poll_once(now=NOW)
    assert runner.get_status(note_id).phase == AgentRunPhase.RUNNING
    runner.poll_once(now=NOW + timedelta(seconds=2))
    assert runner.get_status(note_id) is None
    assert runner.snapshot_prefixes() == {}
    assert changes, "monitor should notify overlay on status change"
    assert in_progress_store.read_newest_first() == ["task"]


def test_runner_restores_rebooted_inactive_bookmark_as_done_on_initial_poll():
    """The first post-reboot poll restores a persisted bookmark as DONE."""
    note_id = "note-rebooted"
    registry = [
        {
            "id": "session-rebooted",
            "kind": "codex",
            "tmux_name": "acc-codex-rebooted",
            "launch_env": {
                "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": note_id,
            },
        }
    ]
    logger = MagicMock()

    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: [],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: registry,
        logger=logger,
    )

    runner.poll_once(now=NOW)

    status = runner.get_status(note_id)
    assert status is not None
    assert status.phase == AgentRunPhase.DONE
    assert runner.snapshot_prefixes()[note_id].startswith("[DONE — ")
    assert runner.get_attachable_session_id(note_id) == "session-rebooted"
    assert any(
        call.args == ("agent_monitor/runner.py:status_phase_changed",)
        and call.kwargs.get("note_id") == note_id
        and call.kwargs.get("phase") == "DONE"
        for call in logger.info.call_args_list
    )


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
def test_map_tracker_agents_dead_linked_run_reports_done():
    """A tracker row that lost its turn and tmux backing renders DONE."""
    agents = [
        {
            "phrase_automation_note_id": "done-note",
            "active_turn": False,
            "started_at": (NOW - timedelta(minutes=30)).isoformat(),
            "ended_at": (NOW - timedelta(minutes=2)).isoformat(),
            "kind": "codex",
            "token": "codex-finished",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(agents, tmux_sessions=[], now=NOW)
    assert mapped["done-note"].phase == AgentRunPhase.DONE
    prefix = format_agent_status_prefix(mapped["done-note"], now=NOW)
    assert prefix.startswith("[DONE — ")


def test_map_tracker_agents_inactive_live_shell_turns_done_after_timeout():
    """An ended turn cannot remain RUNNING forever just because its shell lives."""
    agents = [
        {
            "phrase_automation_note_id": "stale-note",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-stale",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-stale"],
        tmux_writes={"acc-grok-stale": NOW - timedelta(minutes=3)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["stale-note"].phase == AgentRunPhase.DONE


def test_map_tracker_agents_recent_inactive_live_shell_stays_running():
    """A recently active shell receives the inactivity grace period."""
    agents = [
        {
            "phrase_automation_note_id": "recent-note",
            "active_turn": False,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-recent",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-recent"],
        tmux_writes={"acc-grok-recent": NOW - timedelta(seconds=30)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["recent-note"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_active_turn_ignores_inactivity_timeout():
    """A genuinely active turn may think quietly longer than the shell timeout."""
    agents = [
        {
            "phrase_automation_note_id": "thinking-note",
            "active_turn": True,
            "active_started_at": (NOW - timedelta(minutes=10)).isoformat(),
            "tmux_name": "acc-grok-thinking",
            "kind": "grok",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=["acc-grok-thinking"],
        tmux_writes={"acc-grok-thinking": NOW - timedelta(minutes=3)},
        inactive_done_seconds=120,
        now=NOW,
    )

    assert mapped["thinking-note"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_pane_write_after_pulse_flips_attn_back():
    """A pane write newer than the pulse means the question was answered."""
    pulse_at = NOW - timedelta(seconds=20)
    agent = {
        "phrase_automation_note_id": "n-resume",
        "active_turn": True,
        "active_started_at": (NOW - timedelta(seconds=3)).isoformat(),
        "tmux_name": "acc-codex-resume",
        "kind": "codex",
    }
    stale = map_tracker_agents_to_note_statuses(
        [agent],
        tmux_sessions=["acc-codex-resume"],
        attention_pulse_at={"n-resume": pulse_at},
        tmux_writes={"acc-codex-resume": pulse_at - timedelta(seconds=5)},
        now=NOW,
    )
    assert stale["n-resume"].phase == AgentRunPhase.ATTN
    resumed = map_tracker_agents_to_note_statuses(
        [agent],
        tmux_sessions=["acc-codex-resume"],
        attention_pulse_at={"n-resume": pulse_at},
        tmux_writes={"acc-codex-resume": NOW - timedelta(seconds=2)},
        now=NOW,
    )
    assert resumed["n-resume"].phase == AgentRunPhase.RUNNING


def test_map_tracker_agents_dead_run_ignores_stale_pulse():
    """DONE wins over a leftover attention pulse from the finished run."""
    agents = [
        {
            "phrase_automation_note_id": "n-dead",
            "active_turn": False,
            "ended_at": (NOW - timedelta(seconds=30)).isoformat(),
            "kind": "claude",
        }
    ]
    mapped = map_tracker_agents_to_note_statuses(
        agents,
        tmux_sessions=[],
        attention_pulse_at={"n-dead": NOW - timedelta(seconds=45)},
        now=NOW,
    )
    assert mapped["n-dead"].phase == AgentRunPhase.DONE


def test_latest_attention_pulse_at_keeps_newest_per_note(pulses_path):
    older = NOW - timedelta(seconds=90)
    newer = NOW - timedelta(seconds=10)
    record_attention_pulse("n-multi", at=older, pulses_path=pulses_path)
    record_attention_pulse("n-multi", at=newer, pulses_path=pulses_path)
    latest = latest_attention_pulse_at(now=NOW, pulses_path=pulses_path)
    assert latest["n-multi"] == newer


def test_record_attention_pulse_prunes_expired_entries(pulses_path):
    ancient = NOW - timedelta(seconds=PULSE_RETENTION_SECONDS + 60)
    record_attention_pulse("n-old", at=ancient, pulses_path=pulses_path)
    record_attention_pulse("n-new", at=NOW, pulses_path=pulses_path)
    stored = json.loads(pulses_path.read_text(encoding="utf-8"))["pulses"]
    ids = {entry["note_id"] for entry in stored}
    assert ids == {"n-new"}


def test_runner_arms_shutdown_after_agent_pane_goes_quiet():
    """The monitor folds live panes into the controller and powers off once idle."""
    from src.agent_monitor.auto_shutdown import AutoShutdownConfig, AutoShutdownController

    pane = {"value": "agent line 1"}
    fired: list[bool] = []
    controller = AutoShutdownController(
        AutoShutdownConfig(idle_seconds=100.0, arm_on_start=True),
        trigger=lambda: fired.append(True),
        logger=MagicMock(),
    )
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-quiet"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        auto_shutdown=controller,
        logger=MagicMock(),
    )

    # Establish the fingerprint, then register a genuine write.
    runner.poll_once(now=NOW)
    pane["value"] = "agent line 2"
    runner.poll_once(now=NOW + timedelta(seconds=1))
    # Pane now stays constant (agent stopped printing).
    runner.poll_once(now=NOW + timedelta(seconds=90))
    assert fired == []
    runner.poll_once(now=NOW + timedelta(seconds=101))
    assert fired == [True]
    assert controller.has_fired is True


def test_runner_without_controller_does_not_shutdown():
    """A ``None`` controller keeps the monitor entirely free of shutdown behavior."""
    pane = {"value": "line"}
    runner = AgentMonitorRunner(
        list_tmux_sessions=lambda: ["acc-codex-quiet"],
        read_state=lambda: {"agents": {}},
        read_registry=lambda: [],
        list_tmux_window_titles=lambda: {},
        capture_pane_tail=lambda _session: pane["value"],
        history_size_for=lambda _session: 1,
        logger=MagicMock(),
    )
    # Should complete polls without error and never attempt a shutdown.
    runner.poll_once(now=NOW)
    runner.poll_once(now=NOW + timedelta(seconds=500))


def test_update_tmux_pane_activity_prunes_dead_sessions():
    """Fingerprints for ended sessions must not accumulate across polls.

    The monitor polls several times per second for the whole agent fleet, so a
    per-session record that is never dropped grows without bound over a long
    uptime as short-lived ``acc-*`` sessions come and go.
    """
    state = TmuxPaneActivityState()
    update_tmux_pane_activity(
        ["acc-claude-old"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
        history_size_for=lambda _session: 1,
    )
    assert "acc-claude-old" in state.by_session

    update_tmux_pane_activity(
        ["acc-claude-new"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
        history_size_for=lambda _session: 1,
    )
    assert "acc-claude-old" not in state.by_session
    assert "acc-claude-new" in state.by_session


def test_default_tmux_history_sizes_batches_every_pane(monkeypatch):
    """One tmux call must return history sizes for the whole fleet."""
    from types import SimpleNamespace

    from src.agent_monitor import tmux_activity

    calls: list[list[str]] = []

    def fake_run(cmd, **_kwargs):
        calls.append(cmd)
        return SimpleNamespace(
            returncode=0,
            stdout="acc-a\t10\nacc-a\t42\nacc-b\t7\nmalformed\n\t9\n",
        )

    monkeypatch.setattr(tmux_activity.shutil, "which", lambda _name: "/usr/bin/tmux")
    monkeypatch.setattr(tmux_activity.subprocess, "run", fake_run)

    sizes = tmux_activity.default_tmux_history_sizes()

    assert sizes == {"acc-a": 42, "acc-b": 7}
    assert len(calls) == 1
    assert "list-panes" in calls[0]


def test_update_tmux_pane_activity_uses_one_batched_history_lookup(monkeypatch):
    """The per-session history probe must not spawn one subprocess per session."""
    from src.agent_monitor import tmux_activity

    calls = {"count": 0}

    def fake_sizes() -> dict[str, int]:
        calls["count"] += 1
        return {"acc-a": 1, "acc-b": 2, "acc-c": 3}

    monkeypatch.setattr(tmux_activity, "default_tmux_history_sizes", fake_sizes)
    state = TmuxPaneActivityState()

    update_tmux_pane_activity(
        ["acc-a", "acc-b", "acc-c"],
        state=state,
        capture_pane_tail=lambda _session: "hello",
    )

    assert calls["count"] == 1
    assert state.by_session["acc-a"]["history_size"] == 1
    assert state.by_session["acc-c"]["history_size"] == 3

    # No live sessions must not touch tmux at all.
    update_tmux_pane_activity([], state=state, capture_pane_tail=lambda _session: "hello")
    assert calls["count"] == 1


# --- shutdown working-session reporting --------------------------------------


def test_working_sessions_uses_the_running_write_threshold():
    """Only panes that wrote inside the RUNNING window count as working.

    Regression: the banner used the live tmux fleet size, so 13 parked windows
    reported "13 agents still working" while two agents were actually busy.
    """
    runner = AgentMonitorRunner()
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)
    threshold = runner._idle_done_threshold_seconds
    tmux_writes = {
        "acc-busy": now,
        "acc-just-inside": now - timedelta(seconds=threshold * 0.9),
        "acc-parked": now - timedelta(seconds=threshold + 60),
    }

    working = runner._working_sessions(tmux_writes, now)

    assert working == {"acc-busy", "acc-just-inside"}


def test_working_sessions_treats_future_writes_as_working():
    """Clock skew must not demote a pane that just wrote."""
    runner = AgentMonitorRunner()
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)

    working = runner._working_sessions({"acc-a": now + timedelta(seconds=5)}, now)

    assert working == {"acc-a"}


def test_working_sessions_empty_when_threshold_disabled():
    """A non-positive threshold disables the RUNNING rule entirely."""
    runner = AgentMonitorRunner()
    runner._idle_done_threshold_seconds = 0
    now = datetime(2026, 8, 3, 12, 0, tzinfo=timezone.utc)

    assert runner._working_sessions({"acc-a": now}, now) == set()
