"""Gtk/Tk clipboard read fallback strategies."""

from ...base_component import BaseComponent


class _ToolkitReader(BaseComponent):
    """Provides Gtk and Tk clipboard read implementations.

    This class is instantiated by the builder to provide standalone
    clipboard readers that don't depend on external command execution.
    """

    def read_with_tk(self) -> str | None:
        """Fallback clipboard read using Tk when external tools are unavailable.

        Returns:
            Clipboard text stripped of whitespace, or None on failure.
        """
        self.log_entry("read_strategies/toolkit.py__read_with_tk")
        try:
            import tkinter as tk  # noqa: ICN001
        except Exception:
            return None

        root = tk.Tk()
        root.withdraw()
        try:
            content = root.clipboard_get()
            return content.strip()
        except tk.TclError:
            return None

    def read_with_gtk_clipboard(self) -> str | None:
        """Fallback clipboard read using Gtk when PyGObject is available.

        Returns:
            Clipboard text stripped of whitespace, or None on failure.
        """
        self.log_entry("read_strategies/toolkit.py__read_with_gtk_clipboard")
        clipboards, gtk_api = self._get_gtk_clipboards()
        if not clipboards or not gtk_api:
            return None
        for clipboard in clipboards:
            text = self._gtk_wait_for_text(clipboard, gtk_api)
            if text:
                return text
        return None

    def _get_gtk_clipboards(self):  # noqa: ANN202
        """Return available Gtk clipboard instances when possible.

        Returns:
            Tuple of (list of clipboard objects, Gtk module or None).
        """
        self.log_entry("read_strategies/toolkit.py__get_gtk_clipboards")
        try:
            import gi  # noqa: F401

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk, Gdk  # noqa: F401
        except Exception:
            return [], None

        try:
            Gtk.init([])
        except Exception:
            pass

        display = Gdk.Display.get_default()
        if not display:
            try:
                display = Gdk.Display.open(None)
            except Exception:
                display = None
        if not display:
            return [], None

        clipboards = []
        clipboard = Gtk.Clipboard.get_default(display) or Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        if clipboard:
            clipboards.append(clipboard)
        try:
            primary = Gtk.Clipboard.get(Gdk.SELECTION_PRIMARY)
            if primary:
                clipboards.append(primary)
        except Exception:
            pass

        return clipboards, Gtk

    def _gtk_wait_for_text(self, clipboard, gtk_api):  # noqa: ANN202, ANN001
        """Try synchronous then event-driven clipboard reads to cope with async backends.

        Args:
            clipboard: A Gtk.Clipboard instance.
            gtk_api: The Gtk module for event iteration.

        Returns:
            Clipboard text stripped of whitespace, or None on failure.
        """
        self.log_entry("read_strategies/toolkit.py__gtk_wait_for_text")
        try:
            text = clipboard.wait_for_text()
            if text:
                return text.strip()
        except Exception:
            text = None

        received: dict[str, str | None] = {"text": None}
        done: dict[str, bool] = {"flag": False}

        def _on_text(_clipboard, text, _data=None):  # noqa: ANN001, ANN202
            """Capture clipboard text received from the async callback."""
            received["text"] = text
            done["flag"] = True

        try:
            clipboard.request_text(_on_text, None)
            for _ in range(50):
                if done["flag"]:
                    break
                while gtk_api.events_pending():
                    gtk_api.main_iteration_do(False)
        except Exception:
            return None

        if received["text"]:
            return received["text"].strip()
        return None


# Module-level singleton instance
_reader = _ToolkitReader()


def build_strategies():  # noqa: ANN202
    """Return clipboard read strategies for Gtk/Tk fallbacks.

    Returns:
        List of ClipboardReadStrategy instances.
    """
    from . import ClipboardReadStrategy  # noqa: F811

    return [
        ClipboardReadStrategy("gtk", _reader.read_with_gtk_clipboard),
        ClipboardReadStrategy("tk", _reader.read_with_tk),
    ]
