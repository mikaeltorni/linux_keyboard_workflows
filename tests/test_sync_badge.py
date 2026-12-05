"""Tests for the sync-status badge marker transport.

The badge rides inside the normal overlay ``UPDATE`` payload as a private-use
marker line so it can cross the helper-process boundary without a new protocol
command, and so the notes text-rendering code never sees it.
"""

from __future__ import annotations

from src.overlay.sync_badge import (
    SYNC_BADGE_MARKER,
    extract_sync_badge,
    inject_sync_badge,
)
from src.overlay.text_protocol import escape_overlay_text, unescape_overlay_text


def test_inject_prepends_badge_on_its_own_line():
    assert inject_sync_badge("body", "synced 3h") == f"{SYNC_BADGE_MARKER}synced 3h\nbody"


def test_inject_with_empty_badge_is_a_noop():
    assert inject_sync_badge("body", "") == "body"


def test_inject_preserves_multiline_body():
    body = "line one\nline two\nline three"
    injected = inject_sync_badge(body, "↑2 5m")
    badge, remaining = extract_sync_badge(injected)
    assert badge == "↑2 5m"
    assert remaining == body


def test_extract_returns_none_when_no_badge():
    assert extract_sync_badge("plain text") == (None, "plain text")


def test_extract_empty_payload_is_none():
    assert extract_sync_badge("") == (None, "")


def test_extract_badge_without_trailing_newline_empties_body():
    assert extract_sync_badge(f"{SYNC_BADGE_MARKER}synced 1h") == ("synced 1h", "")


def test_extract_marker_followed_immediately_by_newline_is_empty_badge():
    assert extract_sync_badge(f"{SYNC_BADGE_MARKER}\nbody") == ("", "body")


def test_round_trip_through_text_protocol_escape():
    """The marker is not a backslash or newline, so it survives the line escape."""
    payload = inject_sync_badge("📝 notes\n▶ sel", "synced 3h")
    escaped = escape_overlay_text(payload)
    assert "\n" not in escaped  # the whole payload is now one physical line
    restored = unescape_overlay_text(escaped)
    badge, body = extract_sync_badge(restored)
    assert badge == "synced 3h"
    assert body == "📝 notes\n▶ sel"
