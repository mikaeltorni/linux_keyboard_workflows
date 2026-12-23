"""Text layout shared by the corner toasts."""

from __future__ import annotations


def wrap_toast_text(note_text: str, max_line_chars: int) -> str:
    """Wrap text onto short lines at word boundaries.

    Parameters: note_text - raw text; max_line_chars - soft limit per line.
    Returns: trimmed, wrapped text, or ``(empty)`` when blank.
    """
    normalized = (note_text or "").strip()
    if not normalized:
        return "(empty)"
    words = normalized.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= max_line_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)
