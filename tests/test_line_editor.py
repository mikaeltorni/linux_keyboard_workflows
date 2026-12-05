"""Tests for the reusable LineEditor used by overlay text-entry modes."""

from evdev import ecodes

from src.hotkey.line_editor import CARET, LineEditor


def _apply(editor, keycode, ctrl=False):
    return editor.apply_editing_key(keycode, ctrl)


def test_insert_advances_cursor():
    editor = LineEditor()
    for char in "ls":
        editor.insert(char)
    assert editor.buffer == "ls"
    assert editor.cursor == 2


def test_insert_at_cursor_middle():
    editor = LineEditor("ls")
    _apply(editor, ecodes.KEY_LEFT)
    editor.insert("o")
    assert editor.buffer == "los"
    assert editor.cursor == 2


def test_render_places_caret_at_cursor():
    editor = LineEditor("abc")
    _apply(editor, ecodes.KEY_LEFT)
    assert editor.render() == f"ab{CARET}c"


def test_arrows_clamp_at_edges():
    editor = LineEditor("ab")
    for _ in range(5):
        _apply(editor, ecodes.KEY_LEFT)
    assert editor.cursor == 0
    for _ in range(5):
        _apply(editor, ecodes.KEY_RIGHT)
    assert editor.cursor == 2


def test_home_and_end():
    editor = LineEditor("abc")
    assert _apply(editor, ecodes.KEY_HOME)
    assert editor.cursor == 0
    assert _apply(editor, ecodes.KEY_END)
    assert editor.cursor == 3


def test_ctrl_word_navigation():
    editor = LineEditor("cd ros")
    _apply(editor, ecodes.KEY_LEFT, ctrl=True)
    assert editor.cursor == 3
    _apply(editor, ecodes.KEY_LEFT, ctrl=True)
    assert editor.cursor == 0


def test_backspace_and_delete():
    editor = LineEditor("abc")
    _apply(editor, ecodes.KEY_LEFT)
    _apply(editor, ecodes.KEY_BACKSPACE)
    assert editor.buffer == "ac"
    assert editor.cursor == 1
    _apply(editor, ecodes.KEY_HOME)
    _apply(editor, ecodes.KEY_DELETE)
    assert editor.buffer == "c"


def test_ctrl_w_deletes_word_before_cursor():
    editor = LineEditor("cd ros")
    assert _apply(editor, ecodes.KEY_W, ctrl=True)
    assert editor.buffer == "cd "


def test_ctrl_u_and_ctrl_k():
    editor = LineEditor("cd ros")
    _apply(editor, ecodes.KEY_LEFT)
    _apply(editor, ecodes.KEY_U, ctrl=True)
    assert editor.buffer == "s"
    editor.reset("cd ros")
    _apply(editor, ecodes.KEY_HOME)
    _apply(editor, ecodes.KEY_RIGHT)
    _apply(editor, ecodes.KEY_K, ctrl=True)
    assert editor.buffer == "c"


def test_non_editing_key_returns_false():
    editor = LineEditor("x")
    assert _apply(editor, ecodes.KEY_F12) is False


def test_caret_glyph_is_right_anchored_block():
    """The caret must not leave a blank gap before the next character.

    The previous glyph (U+258F, left one-eighth block) drew ink only at the
    left of its cell, so the rest of the cell was blank and the following
    character appeared one cell later -- rendering ``te▏sting`` as
    "te sting". The replacement (U+2595, right one-eighth block) puts the ink
    at the cell's right edge so it sits flush against the typed text with no
    spurious gap.
    """
    from src.hotkey.line_editor import CARET

    assert CARET == "█", f"caret glyph changed unexpectedly: {CARET!r}"
    editor = LineEditor("Testing")
    editor.cursor = 2  # after "Te"
    rendered = editor.render()
    # No space may appear around the caret, and the caret must be the marker.
    assert " " not in rendered
    assert rendered == "Te█sting"


def test_render_inserts_caret_without_spaces():
    """render() joins buffer + caret + remainder with no added whitespace."""
    editor = LineEditor("abc")
    editor.cursor = 1
    assert editor.render() == "a█bc"
