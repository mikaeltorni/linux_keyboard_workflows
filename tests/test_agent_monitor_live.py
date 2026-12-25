"""Tests for test_agent_monitor: live scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from src.agent_monitor.stale_pane import live_text_box_present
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


def _antigravity_pane(
    composer_body: str,
    footer: str,
    subagent_rows: tuple[str, ...] = (),
) -> str:
    """Build a captured Antigravity CLI pane with optional subagent tray.

    Parameters: composer_body - lines shown inside the composer; footer - status
        line below the bottom rule; subagent_rows - optional Agent(...) rows.
    Returns: captured pane text.
    """
    print(f"composer_body={composer_body!r}, footer={footer!r}, subagent_rows={subagent_rows!r}")
    rule = "─" * 79
    lines = [
        "prior assistant output",
        rule,
        composer_body,
        rule,
    ]
    if subagent_rows:
        lines.extend(subagent_rows)
        lines.append(rule)
    lines.append(footer)
    result = "\n".join(lines) + "\n"
    print(f"result=<{len(result)} chars>")
    return result


@pytest.mark.parametrize(
    ("composer_body", "footer", "subagent_rows"),
    [
        (
            "> Accept-edits mode: file edits auto-approved (shift+tab to cycle)",
            "? for shortcuts                                accept-edits · Gemini Neon · high · 1 subagent(s)",
            ("  ● Agent(self: ACC Qwen4 Default Maintainer) · Gemini Neon  Editing files · 5m44s",),
        ),
        (
            "> Accept-edits mode: file edits auto-approved\n  (shift+tab to cycle)",
            "? for shortcuts                                accept-edits · Gemini Neon · max",
            ("  ● Agent(self: ACC Qwen4 Default Maintainer) · Gemini Neon  Test environments risk le",),
        ),
        (
            "> Auto mode: edits & safe commands auto-approved (shift+tab to cycle)",
            "? for shortcuts                                auto · Gemini Neon · xhigh",
            (),
        ),
        (
            "> Auto mode: edits & safe commands\n  auto-approved   (shift+tab to cycle)",
            "? for shortcuts                                auto · Gemini Neon · minimal",
            (
                "  ● Agent(self: Worker One) · Gemini Neon  Running tests · 1m02s",
                "  ✓ Agent(research: Codebase Scout) · Gemini Neon  Done · 18s",
            ),
        ),
        (
            "> Plan mode: research & plan only (shift+tab to cycle)",
            "? for shortcuts                                plan · Gemini Neon",
            (),
        ),
        (
            "> Plan mode: research & plan only\n  (shift+tab to cycle)",
            "? for shortcuts",
            ("  ○ Agent(self: Planner) · Gemini Neon  Waiting · 9s",),
        ),
        (
            "> Best-of-N mode: parallel arms, /model to pick models (shift+tab to cycle)",
            "? for shortcuts                                best-of-n · Gemini Neon · high · 2 subagent(s)",
            (
                "  ◉ Agent(self: Arm 1) · Gemini Neon  Thinking · 45s",
                "  ✗ Agent(self: Arm 2) · Gemini Neon  Failed · 30s",
            ),
        ),
        (
            "> Best-of-N mode: parallel arms,\n  /model to pick models (shift+tab to cycle)",
            "? for shortcuts                                default · Gemini Neon · ultra",
            (),
        ),
    ],
)
def test_antigravity_mode_placeholders_and_subagent_tray_are_not_drafts(
    composer_body: str,
    footer: str,
    subagent_rows: tuple[str, ...],
):
    """Antigravity mode placeholders and subagent tray rows must never count as drafts.

    Parameters: composer_body - placeholder text in composer; footer - status bar
        line; subagent_rows - zero or more active subagent tray lines.
    Returns: None.
    """
    print(f"composer_body={composer_body!r}, footer={footer!r}, subagent_rows={subagent_rows!r}")
    pane = _antigravity_pane(composer_body, footer, subagent_rows)
    assert live_text_box_present(pane) is True
    assert live_text_box_draft_text(pane) == ""
    assert live_text_box_has_draft(pane) is False
    print(None)


def test_antigravity_typed_draft_with_subagent_tray_and_near_miss_placeholder():
    """Typed drafts stay intact above subagent trays and near-miss placeholders count as drafts.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    subagents = (
        "  ● Agent(self: ACC Qwen4 Default Maintainer) · Gemini Neon  Editing files · 5m44s",
        "  ● Agent(research: Narrow Truncated) · Gemini Neon  Test environments risk le",
    )
    footer = "? for shortcuts                                accept-edits · Gemini Neon · high · 2 subagent(s)"
    typed_pane = _antigravity_pane("> check the failing test\n  and keep the tray out", footer, subagents)
    assert live_text_box_present(typed_pane) is True
    assert live_text_box_has_draft(typed_pane) is True
    assert live_text_box_draft_text(typed_pane) == "check the failing test\nand keep the tray out"

    near_miss = _antigravity_pane(
        "> Accept-edits mode: file edits auto-approved (shift+tab to cycle) please verify",
        "? for shortcuts                                accept-edits · Gemini Neon · max",
        subagents,
    )
    assert live_text_box_present(near_miss) is True
    assert live_text_box_has_draft(near_miss) is True
    assert (
        live_text_box_draft_text(near_miss)
        == "Accept-edits mode: file edits auto-approved (shift+tab to cycle) please verify"
    )
    print(None)
