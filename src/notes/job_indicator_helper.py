"""Render background jobs in the desktop taskbar via StatusNotifierItem."""

import os
import sys

import gi

gi.require_version("AyatanaAppIndicator3", "0.1")
gi.require_version("Gtk", "3.0")
from gi.repository import AyatanaAppIndicator3 as AppIndicator, GLib, Gtk

from ..overlay.overlay_helper import _make_stdin_watch, install_parent_death_signal
from ..overlay.text_protocol import unescape_overlay_text


class JobIndicator:
    """Publish job status in the taskbar with details in its click menu."""

    def __init__(self):
        """Create a passive indicator and its menu without mapping a window.

        Parameters: self - jobs indicator being initialized.
        Returns: None.
        """
        print(f"self={object.__repr__(self)}")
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
        print(f"self={object.__repr__(self)} line={line}")
        command, _, argument = line.partition(" ")
        if command == "UPDATE":
            self.update(unescape_overlay_text(argument))
        elif command == "HIDE":
            self.indicator.set_status(AppIndicator.IndicatorStatus.PASSIVE)
        result = command != "QUIT"
        print(result)
        return result

    def update(self, body: str) -> None:
        """Show the latest job summary and replace the menu details.

        Parameters: self - jobs indicator; body - formatted job snapshot.
        Returns: None.
        """
        print(f"self={object.__repr__(self)} body={body}")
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


def main() -> None:
    """Connect the taskbar indicator to the shared nonblocking stdin protocol.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    install_parent_death_signal()
    if Gtk.init_check()[0]:
        helper = JobIndicator()
        fd = sys.stdin.fileno()
        os.set_blocking(fd, False)
        GLib.io_add_watch(fd, GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR,
                          _make_stdin_watch(helper, fd))
        Gtk.main()
    print(None)


if __name__ == "__main__":
    main()
