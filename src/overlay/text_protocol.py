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

from .. import native


def escape_overlay_text(text: str) -> str:
    """Encode ``text`` so it occupies a single protocol line.
    Parameters: text - raw payload, which may contain newlines or backslashes.
    Returns: the payload with backslashes and newlines escaped for one line.
    """
    # No trace: this runs on the grabbed input thread; quiet native calls stay silent.
    return native.call("overlay_escape", quiet=True, text=text)


def unescape_overlay_text(text: str) -> str:
    """Decode a payload produced by :func:`escape_overlay_text`.

    Unknown escape pairs and trailing backslashes remain unchanged.
    Parameters: text - escaped payload received on a single protocol line.
    Returns: the original text with recognized backslash escapes decoded.
    """
    # No trace: this runs on the grabbed input thread; quiet native calls stay silent.
    return native.call("overlay_unescape", quiet=True, text=text)
