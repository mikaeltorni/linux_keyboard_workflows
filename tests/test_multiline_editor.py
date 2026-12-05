"""Tests for MultiLineEditor: newline insertion and line-aware navigation."""

from evdev import ecodes

from src.hotkey.line_editor import CARET
from src.hotkey.multiline_editor import MultiLineEditor


def _apply(editor, keycode, ctrl=False):
    return editor.apply_editing_key(keycode, ctrl)


def test_insert_newline_splits_lines():
    editor = MultiLineEditor("ab")
    editor.insert("\n")
    editor.insert("c")
    assert editor.buffer == "ab\nc"
    assert editor.cursor == len("ab\nc")


def test_down_moves_to_next_line_same_column():
    editor = MultiLineEditor("abcd\nefgh")
    editor.cursor = 2  # after "ab" on the first line
    assert _apply(editor, ecodes.KEY_DOWN) is True
    assert editor.cursor == len("abcd\n") + 2  # after "ef" on the second line


def test_up_moves_to_previous_line_same_column():
    editor = MultiLineEditor("abcd\nefgh")
    editor.cursor = len("abcd\n") + 3  # after "efg"
    assert _apply(editor, ecodes.KEY_UP) is True
    assert editor.cursor == 3  # after "abc" on the first line


def test_down_clamps_column_to_shorter_line():
    editor = MultiLineEditor("abcdef\ngh")
    editor.cursor = 5  # column 5 on the long first line
    assert _apply(editor, ecodes.KEY_DOWN) is True
    assert editor.cursor == len("abcdef\n") + 2  # clamped to end of "gh"


def test_up_at_first_line_returns_false():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = 1  # first line
    assert _apply(editor, ecodes.KEY_UP) is False
    assert editor.cursor == 1  # unchanged so the caller can handle it


def test_down_at_last_line_returns_false():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = len("abc\nde")  # last line
    assert _apply(editor, ecodes.KEY_DOWN) is False
    assert editor.cursor == len("abc\nde")


def test_single_line_up_and_down_return_false():
    """A note with no newlines behaves like the single-line editor for arrows."""
    editor = MultiLineEditor("hello")
    editor.cursor = 2
    assert _apply(editor, ecodes.KEY_UP) is False
    assert _apply(editor, ecodes.KEY_DOWN) is False
    assert editor.cursor == 2


def test_home_and_end_are_line_relative():
    editor = MultiLineEditor("abc\ndefg")
    editor.cursor = len("abc\nde")
    assert _apply(editor, ecodes.KEY_HOME)
    assert editor.cursor == len("abc\n")  # start of the second line
    assert _apply(editor, ecodes.KEY_END)
    assert editor.cursor == len("abc\ndefg")  # end of the second line


def test_ctrl_home_and_ctrl_end_span_whole_note():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = len("abc\nd")
    assert _apply(editor, ecodes.KEY_HOME, ctrl=True)
    assert editor.cursor == 0
    assert _apply(editor, ecodes.KEY_END, ctrl=True)
    assert editor.cursor == len("abc\ndef")


def test_ctrl_u_deletes_to_line_start_only():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = len("abc\nde")
    assert _apply(editor, ecodes.KEY_U, ctrl=True)
    assert editor.buffer == "abc\nf"


def test_ctrl_k_deletes_to_line_end_only():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = len("abc\nd")
    assert _apply(editor, ecodes.KEY_K, ctrl=True)
    assert editor.buffer == "abc\nd"


def test_backspace_at_line_start_joins_lines():
    editor = MultiLineEditor("abc\ndef")
    editor.cursor = len("abc\n")  # start of the second line
    assert _apply(editor, ecodes.KEY_BACKSPACE)
    assert editor.buffer == "abcdef"
    assert editor.cursor == 3


def test_left_wraps_across_the_line_break():
    editor = MultiLineEditor("ab\ncd")
    editor.cursor = len("ab\n")  # start of the second line
    _apply(editor, ecodes.KEY_LEFT)
    assert editor.cursor == len("ab")  # end of the first line


def test_render_places_caret_within_multiline_buffer():
    editor = MultiLineEditor("ab\ncd")
    editor.cursor = len("ab\nc")
    assert editor.render() == f"ab\ncd"[: editor.cursor] + CARET + "d"
