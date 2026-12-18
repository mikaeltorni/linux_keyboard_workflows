"""Exercise actual GTK layout, clipboard writes and selective mouse regions."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk
from src.overlay.overlay_window import SequenceOverlayWindow


@pytest.mark.parametrize("prefix", ["", "\t"])
@pytest.mark.parametrize("code", ["printf 'å & <hi>'\n  echo done", "", "x" * 200 + "\n\n  tail\tvalue"])
def test_history_code_click_copies_exact_contents(code, prefix):
    """Click real rendered blocks and verify exact clipboard content.

    Parameters: code - contents including whitespace, Unicode or an empty block; prefix - user indentation.
    Returns: None.
    """
    print(f"code={code} prefix={prefix}")
    from src.overlay.history_code import render_history_lines
    window = SequenceOverlayWindow()
    window._window.set_opacity(0)
    clipboard = Mock()
    from unittest.mock import patch
    clipboard_patch = patch.object(Gtk.Clipboard, "get", return_value=clipboard)
    clipboard_patch.start()
    try:
        rows = render_history_lines("Before\n```sh\n" + code + "\n```\nAfter", 32, prefix=prefix)
        window.set_text("\n".join(rows))
        window.show()
        window._drain_gtk_events()
        assert "```" not in window._label.get_text()
        assert "┌" in window._label.get_text()
        regions = window._history_code_rectangles()
        assert regions
        _, origin_x, origin_y = window._window.get_window().get_origin()
        for rect, payload in regions:
            assert payload == code
            event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
            event.window = window._window.get_window()
            event.button = 1
            event.x_root = origin_x + rect.x + 1
            event.y_root = origin_y + rect.y + 1
            handled = window._window.emit("button-press-event", event)
            assert handled is True
            clipboard.set_text.assert_called_with(code, -1)
        clipboard.reset_mock()
        assert window._on_history_code_click(window._window, SimpleNamespace(
            button=1, x_root=origin_x, y_root=origin_y,
        )) is False
        clipboard.set_text.assert_not_called()
        assert window._on_history_code_click(window._window, SimpleNamespace(
            button=3, x_root=origin_x + regions[0][0].x + 1, y_root=origin_y + regions[0][0].y + 1,
        )) is False
        clipboard.set_text.assert_not_called()
        # The input mask includes only measured code rows; prose stays click-through.
        with patch.object(Gdk.Window, "input_shape_combine_region") as apply_shape:
            window._make_click_through(window._window)
            region = apply_shape.call_args.args[0]
            assert not region.contains_point(0, 0)
            for rect, _ in regions:
                assert region.contains_point(rect.x + 1, rect.y + 1)
        window.set_text("\n".join(rows[2:4]))
        assert all(contents == code for _rect, contents in window._history_code_rectangles())
        window.set_text("ordinary overlay")
        assert window._history_code_rectangles() == []
    finally:
        clipboard_patch.stop()
        window.hide()
        window._window.destroy()
    print(None)


def test_code_copy_confirms_success_and_clears_on_expiry_redraw_and_hide():
    """Confirm real GTK click handling without changing history or clipboard data.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    from unittest.mock import patch
    from gi.repository import GLib
    from src.overlay.history_code import render_history_lines
    window = SequenceOverlayWindow()
    window._window.set_opacity(0)
    clipboard = Mock()
    callbacks = []
    try:
        with patch.object(Gtk.Clipboard, "get", return_value=clipboard), patch.object(
            GLib, "timeout_add", side_effect=lambda ms, callback: callbacks.append(callback) or len(callbacks),
        ), patch.object(GLib, "source_remove") as remove_timer:
            window.set_text("\n".join(render_history_lines("```sh\none\n```\n```\ntwo\n```", 40)))
            window.show()
            before = window._label.get_text()
            rect, contents = window._history_code_rectangles()[0]
            _, origin_x, origin_y = window._window.get_window().get_origin()
            event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
            event.window = window._window.get_window()
            event.button = 1
            event.x_root = origin_x + rect.x + 1
            event.y_root = origin_y + rect.y + 1
            assert window._window.emit("button-press-event", event) is True
            clipboard.set_text.assert_called_with("one\ntwo", -1)
            label = window._copy_confirmation_label
            assert label.get_text() == "Copied"
            assert label.get_visible() is True
            assert window._label.get_text() == before
            assert callbacks
            assert window._window.emit("button-press-event", event) is True
            remove_timer.assert_called_with(1)
            assert callbacks[-1]() is False
            assert label.get_visible() is False
            assert window._window.emit("button-press-event", event) is True
            assert label.get_visible() is True
            window.set_text("plain history")
            assert label.get_visible() is False
            assert window._history_code_rectangles() == []
            window.set_text("\n".join(render_history_lines("```\nthree\n```", 40)))
            rect, _ = window._history_code_rectangles()[0]
            event.x_root = origin_x + rect.x + 1
            event.y_root = origin_y + rect.y + 1
            assert window._window.emit("button-press-event", event) is True
            assert label.get_visible() is True
            window.hide()
            assert label.get_visible() is False
    finally:
        window.hide()
        window._window.destroy()
    print(None)


def test_repository_button_click(monkeypatch, tmp_path):
    """Verify GTK click delivery to a private socket.
    Parameters: monkeypatch - environment isolation; tmp_path - test runtime.
    Returns: None.
    """
    print(f"{monkeypatch=} {tmp_path=}")
    import socket
    import hashlib
    import os
    from src.overlay.overlay_window import EDITOR_BUTTON
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    window = SequenceOverlayWindow()
    window._window.set_opacity(0)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as listener:
        listener.bind("\0acc-terminal-review-" + hashlib.sha256(os.fsencode(tmp_path)).hexdigest())
        listener.settimeout(1)
        window.set_text("Review\n" + EDITOR_BUTTON)
        window.show()
        window._drain_gtk_events()
        (rect, _), = window._history_code_rectangles()
        _, x, y = window._window.get_window().get_origin()
        event = SimpleNamespace(button=1, x_root=x + rect.x + 1, y_root=y + rect.y + 1)
        assert window._on_history_code_click(window._window, event)
        assert listener.recv(128) == b"review-editor"
        from src.overlay.review_button import DECLINE_BUTTON
        window.set_text("Review\n" + EDITOR_BUTTON + "\n" + DECLINE_BUTTON)
        window._drain_gtk_events()
        rect, _ = window._history_code_rectangles()[-1]
        _, x, y = window._window.get_window().get_origin()
        event = SimpleNamespace(button=1, x_root=x + rect.x + 1, y_root=y + rect.y + 1)
        assert window._on_history_code_click(window._window, event)
        assert listener.recv(128) == b"review-decline"
        window.set_text("Other view")
        assert not window._history_code_rectangles()
        window.hide()
    print(None)
