"""Tests for test_agent_monitor: interrupted scenarios (moved from tests/test_agent_monitor.py)."""
from __future__ import annotations

from tests.test_agent_monitor_support import *  # noqa: F401,F403
from tests.test_agent_monitor_support import _apostrophe_bug_agents_and_notes, _clear_attention_pulses, _hex_rgb  # noqa: F401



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
