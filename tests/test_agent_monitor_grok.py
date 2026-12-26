"""Tests for test_agent_monitor: grok scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _hex_rgb  # noqa: F401
from tests.agent_monitor_harness import strip_pane_styling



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
