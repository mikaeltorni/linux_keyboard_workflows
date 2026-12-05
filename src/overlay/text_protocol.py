"""Escaping helpers for the newline-delimited overlay command protocol.

The overlay helper is driven over a line-based stdin protocol (see
:mod:`overlay_helper`): each command occupies exactly one line, so a payload
that itself contains a newline (e.g. the multi-line notes list rendered by the
notes overlay) would corrupt the stream. These helpers encode payload text into
a single physical line and decode it on the helper side, so the rendered label
can still contain real newlines.

The encoding is a minimal, reversible backslash escape:

    ``\\``  ->  ``\\\\``   (a literal backslash)
    newline ->  ``\\n``    (a single line feed)

Both substitutions are symmetric, so command text that already contains a
literal backslash (such as a shell command) round-trips unchanged.

Components:
    - escape_overlay_text: Encode a payload for transmission on one line.
    - unescape_overlay_text: Decode a received payload back to its real text.
"""

from __future__ import annotations


def escape_overlay_text(text: str) -> str:
    """Encode ``text`` so it occupies a single protocol line.

    Args:
        text: The raw payload, which may contain newlines or backslashes.

    Returns:
        The payload with backslashes and newlines escaped so it contains no
        literal newline and decodes losslessly via :func:`unescape_overlay_text`.
    """
    return text.replace("\\", "\\\\").replace("\n", "\\n")


def unescape_overlay_text(text: str) -> str:
    """Decode a payload produced by :func:`escape_overlay_text`.

    A small left-to-right scan is used (rather than chained ``str.replace``
    calls) so the two escape sequences cannot interfere with one another.

    Args:
        text: The escaped payload received on a single protocol line.

    Returns:
        The original text with ``\\n`` restored to newlines and ``\\\\`` to
        single backslashes.
    """
    result: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\\" and index + 1 < length:
            nextc = text[index + 1]
            if nextc == "n":
                result.append("\n")
                index += 2
                continue
            if nextc == "\\":
                result.append("\\")
                index += 2
                continue
        result.append(char)
        index += 1
    return "".join(result)
