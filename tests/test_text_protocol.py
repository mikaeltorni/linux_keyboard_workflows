"""Tests for the overlay line-protocol escape/unescape helpers."""

from src.overlay.text_protocol import escape_overlay_text, unescape_overlay_text


def test_plain_text_is_unchanged():
    assert escape_overlay_text("ls -l") == "ls -l"
    assert unescape_overlay_text("ls -l") == "ls -l"


def test_newlines_are_escaped_to_single_line():
    escaped = escape_overlay_text("a\nb\nc")
    assert "\n" not in escaped
    assert escaped == "a\\nb\\nc"


def test_round_trip_with_newlines():
    original = "line1\nline2\n▶ selected"
    assert unescape_overlay_text(escape_overlay_text(original)) == original


def test_round_trip_preserves_literal_backslashes():
    # A shell command containing a literal backslash-n must survive intact and
    # must NOT be decoded into a newline.
    original = r"echo 'a\nb'"
    escaped = escape_overlay_text(original)
    assert "\n" not in escaped
    assert unescape_overlay_text(escaped) == original


def test_trailing_backslash_is_preserved():
    original = "ends with backslash\\"
    assert unescape_overlay_text(escape_overlay_text(original)) == original


def test_unknown_escape_is_preserved():
    """Leave unrecognized escape pairs untouched during native decoding.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    assert unescape_overlay_text("keep\\qand\\") == "keep\\qand\\"
    print(None)
