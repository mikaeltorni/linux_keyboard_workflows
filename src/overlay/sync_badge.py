"""Marker-based transport for the notes sync-status badge.

The notes sync indicator (sync state vs ``origin/<current-branch>`` plus a
compact "last edited" age) is produced in the interceptor process and rendered
as a separate italic label in the top-right corner of the GTK overlay window.
Because the overlay helper runs in its own process and shares a single
``UPDATE`` command line with the main overlay text, the badge rides inside that
payload as a private-use marker prefix on its own first line. The GTK window
extracts it before the normal notes-markup pass so the rendering helpers in
:mod:`notes_display` never need to know about it.

The marker is a single Unicode private-use character (``\\ue007``) that never
appears in real note text, survives the :mod:`text_protocol` backslash/newline
escape unchanged, and is stripped before markup so it is never shown. It is
deliberately chosen above the row/tag markers in :mod:`notes_display`
(``\\ue000``-``\\ue006``) so it never collides with them.

Components:
    - SYNC_BADGE_MARKER: The private-use prefix identifying a badge line.
    - inject_sync_badge: Prepend a badge line to an overlay payload.
    - extract_sync_badge: Pull a leading badge line back out of a payload.
"""

from __future__ import annotations

# Private-use marker that prefixes the badge line. Chosen to never collide with
# real note text or the row/tag markers in ``notes_display`` (e000-e006).
SYNC_BADGE_MARKER = "\ue007"


def inject_sync_badge(text: str, badge: str) -> str:
    """Prepend a badge line to ``text`` so it travels in one ``UPDATE`` payload.

    The badge occupies its own first line: ``<marker><badge>\\n<text>``. An empty
    badge is a no-op so callers can pass through unconditionally.

    Args:
        text: The original overlay payload (may be empty or multi-line).
        badge: The badge string to show in the corner (e.g. ``synced 3h``).

    Returns:
        ``text`` unchanged when ``badge`` is empty, otherwise the badge line
        followed by ``text``.
    """
    if not badge:
        return text
    return f"{SYNC_BADGE_MARKER}{badge}\n{text}"


def extract_sync_badge(text: str) -> tuple[str | None, str]:
    """Remove a leading badge line injected by :func:`inject_sync_badge`.

    Args:
        text: An overlay payload that may start with a badge line.

    Returns:
        ``(badge, remainder)`` where ``badge`` is the extracted badge string
        (or ``None`` when the payload carries no badge line) and ``remainder``
        is the original payload with the badge line removed. A marker followed
        immediately by a newline yields an empty-string badge, which callers
        treat as "no badge".
    """
    if not text or not text.startswith(SYNC_BADGE_MARKER):
        return None, text
    start = len(SYNC_BADGE_MARKER)
    newline = text.find("\n", start)
    if newline == -1:
        return text[start:], ""
    return text[start:newline], text[newline + 1 :]
