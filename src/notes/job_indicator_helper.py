"""Render background jobs in the desktop taskbar via StatusNotifierItem."""

import os
import signal
import sys

import gi

gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Gtk", "3.0")
from gi.repository import AyatanaAppIndicator3 as AppIndicator, Gio, GLib, Gtk

from ..overlay.overlay_helper import _make_stdin_watch
from ..overlay.text_protocol import unescape_overlay_text
from .job_indicator_guard import watch_test_indicators


_INTERFACE = "org.linuxkeyboardworkflows.Jobs"
_PATH = "/org/linuxkeyboardworkflows/Jobs"
# Allow a failed startup, supervisor backoff and a second remote scan.
_RELOAD_SECONDS = 90


class JobIndicator:
    """Publish job status in the taskbar with details in its click menu."""

    def __init__(self):
        """Create a passive indicator and its menu without mapping a window.

        Parameters: self - jobs indicator being initialized.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        self.visible = False
        self.bus = None
        self.indicator = AppIndicator.Indicator.new(
            "phrase-automation-jobs",
            "emblem-system-symbolic",
            AppIndicator.IndicatorCategory.APPLICATION_STATUS,
        )
        self.indicator.set_title("Background jobs")
        self.menu = Gtk.Menu()
        self.indicator.set_menu(self.menu)
        print(None)

    def handle_line(self, line: str) -> bool:
        """Apply one command from the background writer.

        Parameters: self - jobs indicator; line - one raw protocol line.
        Returns: whether the helper should continue running.
        """
        print(f"self={object.__repr__(self)} line_length={len(line)}")
        command, _, argument = line.partition(" ")
        if command == "UPDATE":
            self.update(unescape_overlay_text(argument))
        elif command == "HIDE":
            self.indicator.set_status(AppIndicator.IndicatorStatus.PASSIVE)
        if command in ("UPDATE", "HIDE", "QUIT"):
            self.visible = command == "UPDATE"
            if self.bus is None and command != "QUIT":
                try:
                    self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
                    self.bus.emit_signal(None, _PATH, _INTERFACE, "Ready", None)
                    self.bus.flush_sync()
                except GLib.Error:
                    self.bus = None
        result = command != "QUIT"
        print(result)
        return result

    def update(self, body: str) -> None:
        """Show the latest job summary and replace the menu details.

        Parameters: self - jobs indicator; body - formatted job snapshot.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} body_length={len(body)}")
        header, *details = body.split("\n")
        _, _, summary = header.partition(" — ")
        self.indicator.set_label(summary, "")
        for old_row in self.menu.get_children():
            old_row.destroy()
        for text in (header, *details):
            row = Gtk.MenuItem.new_with_label(text)
            self.menu.append(row)
            row.show()
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        print(None)

    def wait_for_replacement(self) -> None:
        """Replace stale actions with a bounded status until the new app renders.
        Parameters: self - previously visible notifier whose input pipe closed.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
        loop = GLib.MainLoop()
        self.bus.signal_subscribe(None, _INTERFACE, "Ready", _PATH, None,
                                  Gio.DBusSignalFlags.NONE, lambda *_: loop.quit())
        self.update("⚙ Background jobs — Refreshing…")
        GLib.timeout_add_seconds(_RELOAD_SECONDS, loop.quit)
        loop.run()
        print(None)


def main() -> None:
    """Connect the taskbar indicator to the shared nonblocking stdin protocol.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    # tmux hangs up the entire foreground process group on app reload.
    # The stdin watch removes itself on EOF before we wait for a successor.
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    if Gtk.init_check()[0]:
        # Keep the connection referenced or its subscription disappears.
        guard_connection = watch_test_indicators()
        print(f"guard_connection={guard_connection}")
        helper = JobIndicator()
        fd = sys.stdin.fileno()
        os.set_blocking(fd, False)
        GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          _make_stdin_watch(helper, fd))
        Gtk.main()
        if helper.visible and helper.bus is not None:
            helper.wait_for_replacement()
    print(None)


if __name__ == "__main__":
    main()
