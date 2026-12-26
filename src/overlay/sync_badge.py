"""Marker-based transport for the notes sync-status badge.

The badge rides inside the normal overlay ``UPDATE`` payload as a private-use
marker line so it can cross the helper-process boundary without a new protocol
command. The GTK window extracts it before the normal notes-markup pass.

Components:
    - SYNC_BADGE_MARKER: The private-use prefix identifying a badge line.
    - inject_sync_badge: Prepend a badge line to an overlay payload.
    - extract_sync_badge: Pull a leading badge line back out of a payload.
"""

from __future__ import annotations

from .. import native

# Native owns the marker so transport and compatibility imports cannot drift.
SYNC_BADGE_MARKER = native.call("overlay_badge_marker", quiet=True)


def inject_sync_badge(text: str, badge: str) -> str:
    """Prepend a nonempty badge line to ``text`` for one ``UPDATE`` payload.
    Parameters: text - original overlay payload; badge - private status text.
    Returns: ``text`` unchanged for an empty badge, otherwise the marked badge line and text.
    """
    # No trace: this can run on the grabbed input thread.
    return native.call("overlay_badge_inject", quiet=True, text=text, badge=badge)


def extract_sync_badge(text: str) -> tuple[str | None, str]:
    """Remove a leading badge line injected by :func:`inject_sync_badge`.
    Parameters: text - overlay payload that may start with a badge line.
    Returns: ``(badge, remainder)``; badge is ``None`` when no marker is present.
    """
    # No trace: this can run on the grabbed input thread.
    badge, remainder = native.call("overlay_badge_extract", quiet=True, text=text)
    return badge, remainder
