"""Verify published provider blocks appear in the Notes badge."""
from datetime import datetime, timezone

from src.agent_monitor.published_status import statuses_from_published_snapshot
from src.agent_monitor.status_prefix import format_agent_status_badge


def test_published_rate_badge():
    """Render the provider-block phase received from ACC.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    now = datetime(2026, 10, 7, tzinfo=timezone.utc)
    statuses = statuses_from_published_snapshot({"by_note_id": {"test": {
        "phase": "RATE", "last_activity_at": now.isoformat(),
    }}}, now=now)
    assert "test" in statuses
    text, phase = format_agent_status_badge(statuses["test"], now=now)
    assert phase == "RATE"
    assert "RATE" in text
    print(None)


def test_rate_badge_color():
    """Render RATE with its own readable pink badge color.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from src.overlay.notes_display import AGENT_PHASE_BADGE_COLORS, build_agent_badge
    assert AGENT_PHASE_BADGE_COLORS["RATE"] == "f472b6"
    assert list(AGENT_PHASE_BADGE_COLORS.values()).count("f472b6") == 1
    assert "f472b6" in build_agent_badge("RATE", "RATE")
    print(None)
