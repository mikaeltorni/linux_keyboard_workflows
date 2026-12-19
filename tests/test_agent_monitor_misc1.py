"""Tests for test_agent_monitor: misc1 scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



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




def test_strip_live_text_box_draft_normalizes_empty_and_typed_boxes():
    empty = "output\n› \n  gpt · Context 10% left\n"
    typed = "output\n› hello world\n  gpt · Context 10% left\n"
    assert strip_live_text_box_draft(empty) == strip_live_text_box_draft(typed)
    assert pane_write_fingerprint(history_size=1, pane_text=empty) == pane_write_fingerprint(
        history_size=1, pane_text=typed
    )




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




def test_cline_tool_call_log_line_alone_is_not_attention():
    """Incomplete notify.log payload must not classify until clarify pairs."""
    payload = payload_from_notify_log_line(
        "[notify] Cline event=tool_call project=demo"
    )
    assert payload == {"hookName": "tool_call", "project": "demo"}
    assert not classify_attention_payload(payload)
    completed = synthesize_cline_clarify_payload(payload)
    assert classify_attention_payload(completed)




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
