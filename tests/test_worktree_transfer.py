"""Tests for worktree-transfer pure helpers and ACC argv builders."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

from src.notes.worktree_transfer import (
    ACC_TRANSFER_COMMAND,
    COMPACT_SYSTEM_PROMPT,
    COMPACT_USER_PROMPT_TEMPLATE,
    TRANSFER_READ_HISTORY_INSTRUCTION,
    TRANSFER_USER_INSTRUCTION_HEADER,
    TRANSFER_WORKTREE_INSTRUCTION_TEMPLATE,
    build_acc_transfer_argv,
    build_transfer_prompt,
    compact_transcript_text,
    completion_collection_for_note,
    context_fill_bar,
    context_fill_fraction,
    context_fill_percent,
    estimate_transfer_tokens,
    invoke_acc_transfer,
    model_context_window,
    package_transcript_markdown,
    prefer_transferred_phase,
    resolve_acc_binary,
    transfer_launch_allowed,
)


# --- build_transfer_prompt -------------------------------------------------


def test_build_transfer_prompt_includes_worktree_and_user_text():
    prompt = build_transfer_prompt(
        worktree_path="/home/mk/projects/.worktrees/demo-wt",
        user_prompt="finish the auth middleware",
        note_text="Implement OAuth",
    )
    assert "/home/mk/projects/.worktrees/demo-wt" in prompt
    assert TRANSFER_WORKTREE_INSTRUCTION_TEMPLATE.format(
        path="/home/mk/projects/.worktrees/demo-wt"
    ) in prompt
    assert TRANSFER_USER_INSTRUCTION_HEADER in prompt
    assert "finish the auth middleware" in prompt
    assert "Original task note: Implement OAuth" in prompt
    assert TRANSFER_READ_HISTORY_INSTRUCTION not in prompt


def test_build_transfer_prompt_empty_free_text_reads_history():
    prompt = build_transfer_prompt(
        worktree_path="/wt/path",
        user_prompt="  ",
        transcript_path="/wt/path/tmp/handoff-transcript.md",
    )
    assert TRANSFER_READ_HISTORY_INSTRUCTION in prompt
    assert "Chat transcript file: /wt/path/tmp/handoff-transcript.md" in prompt
    assert TRANSFER_USER_INSTRUCTION_HEADER not in prompt


def test_build_transfer_prompt_compact_labels_transcript():
    prompt = build_transfer_prompt(
        worktree_path="/wt",
        user_prompt="go",
        transcript_path="/wt/tmp/compact.md",
        compact=True,
    )
    assert "Compacted chat-history instructions file: /wt/tmp/compact.md" in prompt


# --- transfer_launch_allowed -----------------------------------------------


def test_launch_allowed_with_user_prompt_even_without_transcript():
    ok, reason = transfer_launch_allowed(
        user_prompt="continue please",
        compact=False,
        transcript_available=False,
    )
    assert ok is True
    assert reason == ""


def test_launch_allowed_empty_prompt_with_full_transcript():
    ok, reason = transfer_launch_allowed(
        user_prompt="",
        compact=False,
        transcript_available=True,
    )
    assert ok is True
    assert reason == ""


def test_launch_fails_when_compact_required_but_unavailable():
    ok, reason = transfer_launch_allowed(
        user_prompt="",
        compact=True,
        transcript_available=True,
        compact_text=None,
    )
    assert ok is False
    assert reason == "compact_unavailable_without_prompt"


def test_launch_allowed_when_compact_body_present():
    ok, reason = transfer_launch_allowed(
        user_prompt="",
        compact=True,
        transcript_available=True,
        compact_text="## Remaining work\n- finish tests",
    )
    assert ok is True
    assert reason == ""


def test_launch_fails_empty_prompt_without_transcript():
    ok, reason = transfer_launch_allowed(
        user_prompt="",
        compact=False,
        transcript_available=False,
    )
    assert ok is False
    assert reason == "empty_prompt_without_transcript"


# --- tokens / context fill -------------------------------------------------


def test_estimate_transfer_tokens_matches_export_heuristic():
    # 4 chars per token; 8 chars → 2 tokens.
    assert estimate_transfer_tokens("abcdefgh") == 2
    assert estimate_transfer_tokens("") == 0
    assert estimate_transfer_tokens(None) == 0


def test_context_fill_fraction_and_percent_against_known_window():
    assert context_fill_fraction(50_000, 200_000) == 0.25
    assert context_fill_percent(50_000, 200_000) == 25
    assert context_fill_fraction(0, 200_000) == 0.0
    assert context_fill_fraction(999_999, 100) == 1.0
    assert context_fill_fraction(10, 0) == 0.0


def test_context_fill_bar_shows_percent_and_counts():
    bar = context_fill_bar(50_000, 200_000, width=10)
    assert "25%" in bar
    assert "50k" in bar or "50.0k" in bar
    assert "200k" in bar or "200.0k" in bar
    assert "█" in bar
    assert "░" in bar


def test_model_context_window_known_and_default():
    assert model_context_window("gpt-6-astra") == 400_000
    assert model_context_window("gpt-6.3-astra") == 272_000
    assert model_context_window("gpt-6.2-astra") == 272_000
    assert model_context_window("gpt-6.1-sol") == 272_000
    assert model_context_window("gpt-6-sol") == 272_000
    assert model_context_window("gpt-6-luna") == 272_000
    assert model_context_window("gpt-5.5") == 400_000
    assert model_context_window("grok-4.7") == 500_000
    assert model_context_window("grok-4.6") == 256_000
    assert model_context_window("claude-opus-5[1m]") == 1_000_000
    assert model_context_window("totally-unknown-model-xyz") == 200_000


# --- TRANSFERRED phase + archive routing -----------------------------------


def test_prefer_transferred_over_done_draft_stopped():
    assert prefer_transferred_phase("DONE", transferred=True) == "TRANSFERRED"
    assert prefer_transferred_phase("DRAFT", transferred=True) == "TRANSFERRED"
    assert prefer_transferred_phase("STOPPED", transferred=True) == "TRANSFERRED"
    assert prefer_transferred_phase("RUNNING", transferred=True) == "RUNNING"
    assert prefer_transferred_phase("ATTN", transferred=True) == "ATTN"
    assert prefer_transferred_phase("DONE", transferred=False) == "DONE"


def test_completion_collection_routes_transferred_to_archive():
    assert completion_collection_for_note(transferred=True) == "used_notes"
    assert completion_collection_for_note(transferred=False) == "done_notes"


# --- ACC argv / invoke -----------------------------------------------------


def test_build_acc_transfer_argv_includes_parameters():
    argv = build_acc_transfer_argv(
        worktree="/wt/demo",
        prompt="keep going",
        session_id="acc-abc",
        compact=True,
        harness="ca",
        model="gpt-5.5",
        effort="-h",
        note_id="note-1",
        notes_file="/tmp/notes.json",
        note_text="task text",
        dry_run=True,
    )
    assert argv[0] == "agent-command-center"
    assert argv[1] == ACC_TRANSFER_COMMAND
    assert "--worktree" in argv and "/wt/demo" in argv
    assert "--prompt" in argv and "keep going" in argv
    assert "--session-id" in argv and "acc-abc" in argv
    assert "--compact" in argv
    assert "--harness" in argv and "ca" in argv
    assert "--model" in argv and "gpt-5.5" in argv
    assert "--effort" in argv and "-h" in argv
    assert "--note-id" in argv and "note-1" in argv
    assert "--dry-run" in argv


def test_invoke_acc_transfer_uses_runner_and_reports_success():
    seen: list[list[str]] = []

    def runner(args):
        seen.append(list(args))
        return subprocess.CompletedProcess(
            args=list(args), returncode=0, stdout="launched\n", stderr=""
        )

    result = invoke_acc_transfer(
        ["agent-command-center", "transfer", "--worktree", "/wt", "--prompt", "x"],
        runner=runner,
    )
    assert result.ok is True
    assert result.returncode == 0
    assert result.stdout == "launched\n"
    assert seen[0][1] == "transfer"
    assert "--worktree" in seen[0]


def test_invoke_acc_transfer_missing_binary():
    def runner(args):
        raise FileNotFoundError("agent-command-center")

    result = invoke_acc_transfer(["agent-command-center", "transfer"], runner=runner)
    assert result.ok is False
    assert result.detail == "acc_binary_missing"


def test_resolve_acc_binary_prefers_first_hit():
    def which(name: str) -> str | None:
        return "/usr/bin/agent-command-center" if name == "agent-command-center" else None

    assert resolve_acc_binary(which=which) == "/usr/bin/agent-command-center"
    assert resolve_acc_binary(which=lambda _n: None) is None


# --- packaging / compact ---------------------------------------------------


def test_package_full_transcript_markdown(tmp_path: Path):
    path = package_transcript_markdown(str(tmp_path), "user: hi\nagent: hello")
    assert path is not None
    written = Path(path)
    assert written.is_file()
    body = written.read_text(encoding="utf-8")
    assert "user: hi" in body
    assert "Chat handoff transcript" in body or "transcript" in body.lower()


def test_package_compact_transcript_markdown(tmp_path: Path):
    path = package_transcript_markdown(
        str(tmp_path),
        "full long transcript",
        compact_body="## Summary\n- do X",
    )
    assert path is not None
    body = Path(path).read_text(encoding="utf-8")
    assert "## Summary" in body
    assert "do X" in body
    assert "full long transcript" not in body


def test_compact_transcript_text_uses_injectable_generator():
    calls: list[tuple[str, str]] = []

    def generate(system_prompt: str, user_prompt: str):
        calls.append((system_prompt, user_prompt))
        return SimpleNamespace(status="ok", text="## Continue\n- finish tests")

    body = compact_transcript_text("long chat…", generate=generate)
    assert body == "## Continue\n- finish tests"
    assert COMPACT_SYSTEM_PROMPT in calls[0][0]
    assert "long chat" in calls[0][1]
    assert COMPACT_USER_PROMPT_TEMPLATE.split("{")[0] in calls[0][1]


def test_compact_transcript_text_returns_none_on_empty():
    assert compact_transcript_text("") is None
    assert compact_transcript_text("  ") is None


# --- status_prefix TRANSFERRED + help catalog --------------------------------

def test_format_agent_status_badge_prefers_transferred():
    from datetime import datetime, timezone
    from src.agent_monitor.status import AgentRunPhase, AgentRunStatus
    from src.agent_monitor.status_prefix import format_agent_status_badge

    status = AgentRunStatus(
        phase=AgentRunPhase.DONE,
        last_activity_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        run_token="t1",
    )
    text, phase = format_agent_status_badge(status, transferred=True)
    assert phase == "TRANSFERRED"
    assert "TRANSFERRED" in text
    # Live running still wins.
    running = AgentRunStatus(
        phase=AgentRunPhase.RUNNING,
        last_activity_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    text2, phase2 = format_agent_status_badge(running, transferred=True)
    assert phase2 == "RUNNING"


def test_transferred_badge_without_status():
    from src.agent_monitor.status_prefix import format_agent_status_badge

    badge = format_agent_status_badge(None, transferred=True)
    assert badge == ("TRANSFERRED", "TRANSFERRED")
    assert format_agent_status_badge(None, transferred=False) is None


def test_help_documents_shift_enter_transfer():
    from src.hotkey.notes_help import HELP_SECTIONS

    keys = {
        entry.keys
        for section in HELP_SECTIONS
        for entry in section.entries
    }
    assert "Shift+Enter" in keys


def test_transfer_background_hex_is_readable_dark_red():
    from src.overlay.notes_display import (
        AGENT_PHASE_BADGE_COLORS,
        TRANSFERRED_BACKGROUND_HEX,
    )

    assert AGENT_PHASE_BADGE_COLORS["TRANSFERRED"] == "c45c5c"
    # Darkened so light text stays readable (not bright yellow/amber).
    assert TRANSFERRED_BACKGROUND_HEX == "6b2e2e"
    r = int(TRANSFERRED_BACKGROUND_HEX[0:2], 16)
    g = int(TRANSFERRED_BACKGROUND_HEX[2:4], 16)
    b = int(TRANSFERRED_BACKGROUND_HEX[4:6], 16)
    assert r < 140 and g < 80 and b < 80


def test_keymap_exports_transfer_continue_keycode():
    from src.hotkey.notes_keymap import TRANSFER_CONTINUE_KEYCODE
    from evdev import ecodes

    assert TRANSFER_CONTINUE_KEYCODE == ecodes.KEY_ENTER
