"""Drive fenced-code rendering through the §+H router and GTK overlay."""
from unittest.mock import MagicMock

from evdev import ecodes
from tests.test_event_router_notes import _router, _event
from src.overlay.notes_display import notes_overlay_markup


def test_history_outlines_closed_fences_and_preserves_navigation(tmp_path):
    """Show framed code from user and agent turns through the history view.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [
        {"role": "user", "text": "Before\n```sh\nprintf 'å & <hi>'\n  echo done\n```\nAfter"},
        {"role": "agent", "text": "```\nsecond command\n```"},
    ], None, (500, 400, 1000, 700))
    plain, markup = notes_overlay_markup(overlay.update.call_args.args[0])
    assert "┌" in plain and "┐" in plain and "└" in plain and "┘" in plain
    assert "│" in plain and "printf 'å & <hi>'" in plain
    assert "```" not in plain
    assert "&lt;hi&gt;" in markup
    assert "click to copy" in plain.lower()
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    assert router._prompt_history_offset == router._prompt_history_message_starts[1]
    router.route(_event(ecodes.KEY_ESC, 1))
    assert router._prompt_history_active is False
    print(None)


def test_unclosed_fence_and_inline_backticks_remain_literal(tmp_path):
    """Keep incomplete and inline fences as ordinary transcript content.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", [
        "inline ```text``` stays\n```sh\nunclosed command",
        {"role": "agent", "text": "```\nclosing fence in another turn"},
    ], None, None)
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert "inline ```text``` stays" in plain
    assert "```sh" in plain
    assert "┌" not in plain
    print(None)


def test_code_continuation_pages_keep_full_copy_payload_and_timestamp(tmp_path):
    """Carry a full block on each page without including its timestamp.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.overlay.history_code import split_history_code_row
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    code = "\n".join("  echo " + str(index) for index in range(40))
    router._show_focused_prompt_history("History", [{
        "role": "agent", "text": "```sh\n" + code + "\n```",
        "at": "2026-10-10T12:00:00Z",
    }], None, (500, 400, 1000, 600))
    for _ in range(3):
        page = overlay.update.call_args.args[0]
        rows = [split_history_code_row(row) for row in page.split("\n")]
        copies = [contents for _visible, contents in rows if contents is not None]
        assert copies and all(contents == code for contents in copies)
        plain, _ = notes_overlay_markup(page)
        assert "echo" in plain
        router.route(_event(ecodes.KEY_PAGEDOWN, 1))
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert "12:00" in plain or "15:00" in plain
    assert "┘" in plain
    print(None)


def test_adjacent_code_merges_by_default_and_f3_toggles_live(tmp_path):
    """Toggle merged chains while preserving exact code and message navigation.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    from src.overlay.history_code import split_history_code_row
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    router._confirm_overlay = overlay
    router._prompt_history_pending = True
    turns = ["opening message", {"role": "agent", "text": (
        "```sh\n  echo å\n```\n \n```bash\nprintf '<&>'\n```\n```\nlast\n```"
    )}]
    router._show_focused_prompt_history("History", turns, None, None)
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert plain.count("┌") == 1
    assert "F3" in plain
    copies = {payload for row in router._prompt_history_lines
              if (payload := split_history_code_row(row)[1]) is not None}
    assert copies == {"  echo å\nprintf '<&>'\nlast"}
    router.route(_event(ecodes.KEY_LEFTCTRL, 1))
    router.route(_event(ecodes.KEY_DOWN, 1))
    router.route(_event(ecodes.KEY_LEFTCTRL, 0))
    assert router._prompt_history_offset == router._prompt_history_message_starts[1]
    assert router.route(_event(ecodes.KEY_F3, 1)) == (False, None, None)
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert plain.count("┌") == 3
    assert router._prompt_history_offset == router._prompt_history_message_starts[1]
    copies = {payload for row in router._prompt_history_lines
              if (payload := split_history_code_row(row)[1]) is not None}
    assert copies == {"  echo å", "printf '<&>'", "last"}
    before = overlay.update.call_count
    router.route(_event(ecodes.KEY_F3, 2))
    router.route(_event(ecodes.KEY_F3, 0))
    assert overlay.update.call_count == before
    assert router.route(_event(ecodes.BTN_LEFT, 1)) == (True, None, None)
    assert router.route(_event(ecodes.BTN_LEFT, 0)) == (True, None, None)
    router.route(_event(ecodes.KEY_F3, 1))
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert plain.count("┌") == 1
    router.route(_event(ecodes.KEY_F3, 1))
    router.route(_event(ecodes.KEY_ESC, 1))
    router._prompt_history_pending = True
    router._show_focused_prompt_history("History", turns, None, None)
    plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
    assert plain.count("┌") == 1
    print(None)


def test_merge_keeps_prose_and_turn_boundaries_and_f3_handles_empty_history(tmp_path):
    """Leave separated code intact and safely toggle an empty/error view.

    Parameters: tmp_path - isolated notes storage.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    router, _ = _router(tmp_path)
    overlay = MagicMock()
    router._confirm_overlay = overlay
    for prompts, error, expected in [
        (["```\nfirst\n```\nExplanation\n```\nsecond\n```"], None, 2),
        (["```\nfirst\n```", "```\nsecond\n```"], None, 2),
        ([], None, 0),
        ([], "history query failed", 0),
    ]:
        router._prompt_history_pending = True
        router._show_focused_prompt_history("History", prompts, error, None)
        for _ in range(2):
            plain, _ = notes_overlay_markup(overlay.update.call_args.args[0])
            assert plain.count("┌") == expected
            if error:
                assert error in plain
            router.route(_event(ecodes.KEY_F3, 1))
        router.route(_event(ecodes.KEY_ESC, 1))
    print(None)
