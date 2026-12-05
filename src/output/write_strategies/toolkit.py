"""Gtk/Tk clipboard write fallback strategies."""

from ...base_component import BaseComponent


class _ToolkitWriter(BaseComponent):
    """Provides Gtk and Tk clipboard write implementations.

    This class is instantiated by the builder to provide standalone
    clipboard writers that don't depend on external command execution.
    """

    def write_with_tk(self, text: str) -> bool:
        """Fallback clipboard write using Tk when external tools are unavailable.

        Args:
            text: The text to write to the clipboard.

        Returns:
            True on success, False on failure.
        """
        self.log_entry(
            "write_strategies/toolkit.py__write_with_tk",
            text_length=len(text),
        )
        try:
            import tkinter as tk  # noqa: ICN001
        except Exception:
            return False

        root = tk.Tk()
        root.withdraw()
        try:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
            return True
        except tk.TclError:
            return False
        finally:
            root.destroy()

    def write_with_gtk_clipboard(self, text: str) -> bool:
        """Fallback clipboard write using Gtk when PyGObject is available.

        Args:
            text: The text to write to the clipboard.

        Returns:
            True on success, False on failure.
        """
        self.log_entry(
            "write_strategies/toolkit.py__write_with_gtk_clipboard",
            text_length=len(text),
        )
        clipboards = self._get_gtk_clipboards()
        if not clipboards:
            return False

        for clipboard in clipboards:
            clipboard.set_text(text, -1)
            clipboard.store()
        return True

    def _get_gtk_clipboards(self):  # noqa: ANN202
        """Return available Gtk clipboard instances when possible.

        Returns:
            List of Gtk.Clipboard objects, or empty list on failure.
        """
        self.log_entry("write_strategies/toolkit.py__get_gtk_clipboards")
        try:
            import gi  # noqa: F401

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk, Gdk  # noqa: F401
        except Exception:
            return []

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
            return []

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

        return clipboards


# Module-level singleton instance
_writer = _ToolkitWriter()


def build_strategies(text):  # noqa: ANN202, ANN002
    """Return clipboard write strategies for Gtk/Tk fallbacks.

    Args:
        text: The text to write to the clipboard.

    Returns:
        List of ClipboardWriteStrategy instances.
    """
    from . import ClipboardWriteStrategy  # noqa: F811

    return [
        ClipboardWriteStrategy("gtk", lambda: _writer.write_with_gtk_clipboard(text)),
        ClipboardWriteStrategy("tk", lambda: _writer.write_with_tk(text)),
    ]
