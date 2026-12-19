"""Tests for test_agent_monitor: live scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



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
