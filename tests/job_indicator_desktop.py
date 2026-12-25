"""Scenarios for the native taskbar item, run by the system Python on a private bus."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import time

_ITEM = "/org/ayatana/NotificationItem/phrase_automation_jobs"
_WATCHER = """<node><interface name="org.kde.StatusNotifierWatcher">
<method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method>
</interface></node>"""
# Only this stand-in's command line resembles the helper of an older checkout.
_OLD_HELPER = """from gi.repository import Gio, GLib
connection = Gio.bus_get_sync(Gio.BusType.SESSION)
print("JOINED", flush=True)
GLib.MainLoop().run()
"""


class Desktop:
    """A stand-in taskbar that records items and their signals."""

    def __init__(self):
        """Join the private bus. Parameters: self - taskbar. Returns: None."""
        print(f"self={object.__repr__(self)}")
        from gi.repository import Gio, GLib

        self.gio, self.glib = Gio, GLib
        self.items, self.signals = [], []
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        node = Gio.DBusNodeInfo.new_for_xml(_WATCHER)
        self.bus.register_object("/StatusNotifierWatcher", node.interfaces[0], self.register, None, None)
        self.bus.signal_subscribe(
            None, None, None, None, None, 0,
            lambda _bus, sender, _path, _interface, name, value: self.signals.append((sender, name, value.unpack())),
        )
        print(None)

    def start(self):
        """Claim the taskbar's name. Parameters: self - taskbar. Returns: None."""
        print(f"self={object.__repr__(self)}")
        self.gio.bus_own_name_on_connection(self.bus, "org.kde.StatusNotifierWatcher", 0, None, None)
        print(None)

    def register(self, _bus, sender, _path, _interface, _method, arguments, invocation):
        """Record an item. Parameters: self - taskbar; D-Bus call values. Returns: None."""
        print(f"sender={sender} arguments={arguments}")
        self.items.append((sender, arguments.unpack()[0]))
        invocation.return_value(None)
        print(None)

    def wait(self, condition, seconds=5):
        """Serve the bus until a condition holds.

        Parameters: self - taskbar; condition - test to poll; seconds - limit.
        Returns: None.
        """
        print(f"condition={condition} seconds={seconds}")
        end = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < end, (self.items, self.signals)
            self.glib.MainContext.default().iteration(False)
            time.sleep(0.002)
        print(None)

    def call(self, owner, path, interface, method, signature, *arguments):
        """Call an item.

        Parameters: self - taskbar; owner, path, interface, method - target;
        signature, arguments - call values.
        Returns: the unpacked reply.
        """
        print(f"owner={owner} method={method} arguments={arguments}")
        value = self.glib.Variant(signature, arguments)
        reply = self.bus.call_sync(owner, path, interface, method, value, None, 0, 3000, None).unpack()
        print(reply)
        return reply

    def properties(self, owner):
        """Read an item. Parameters: self - taskbar; owner - bus name. Returns: its properties."""
        print(f"owner={owner}")
        result, = self.call(
            owner, _ITEM, "org.freedesktop.DBus.Properties", "GetAll", "(s)", "org.kde.StatusNotifierItem")
        print(result)
        return result

    def rows(self, owner):
        """Read a menu. Parameters: self - taskbar; owner - bus name. Returns: its row labels."""
        print(f"owner={owner}")
        _, (_, root, rows) = self.call(
            owner, _ITEM + "/Menu", "com.canonical.dbusmenu", "GetLayout", "(iias)", 0, -1, [])
        assert root == {"children-display": "submenu"}
        result = [row[1]["label"] for row in rows]
        print(result)
        return result


def start_item(program, **settings):
    """Start an item. Parameters: program - its path; settings - extra environment. Returns: its process."""
    print(f"program={program} settings={settings}")
    process = subprocess.Popen([program], stdin=subprocess.PIPE, bufsize=0, env={**os.environ, **settings})
    print(process)
    return process


def publishes(desktop, program):
    """Show, replace and hide one summary, registering with a taskbar that starts later.

    Parameters: desktop - stand-in taskbar; program - item to run.
    Returns: None.
    """
    print(f"desktop={desktop} program={program}")
    item = start_item(program)
    item.stdin.write("UPDATE ⚙ Background jobs — 1 queued\\nfirst\\n_a & b\\\\n\n".encode())
    desktop.wait(lambda: any(name == "Ready" for _, name, _ in desktop.signals))
    assert not desktop.items
    desktop.start()
    desktop.wait(lambda: desktop.items)
    owner, path = desktop.items[0]
    assert path == _ITEM
    assert desktop.properties(owner) == {
        "Id": "phrase-automation-jobs", "Title": "Background jobs", "Category": "ApplicationStatus",
        "Status": "Active", "IconName": "emblem-system-symbolic", "IconThemePath": "", "IconAccessibleDesc": "",
        "AttentionIconName": "", "AttentionAccessibleDesc": "", "Menu": _ITEM + "/Menu",
        "XAyatanaLabel": "1 queued", "XAyatanaLabelGuide": "", "XAyatanaOrderingIndex": 0,
    }
    assert desktop.rows(owner) == ["⚙ Background jobs — 1 queued", "first", "__a & b\\n"]
    desktop.signals.clear()
    item.stdin.write("UPDATE no summary\n".encode())
    desktop.wait(lambda: (owner, "XAyatanaNewLabel", ("", "")) in desktop.signals)
    assert (owner, "LayoutUpdated", (2, 0)) in desktop.signals
    assert desktop.rows(owner) == ["no summary"]
    item.stdin.write(b"HIDE\n")
    desktop.wait(lambda: (owner, "NewStatus", ("Passive",)) in desktop.signals)
    assert desktop.properties(owner)["Status"] == "Passive"
    item.stdin.close()
    assert item.wait(timeout=3) == 0, "a hidden item leaves with its service"
    print(None)


def hands_over(desktop, program):
    """Keep a visible item through a reload until its successor renders.

    Parameters: desktop - stand-in taskbar; program - item to run.
    Returns: None.
    """
    print(f"desktop={desktop} program={program}")
    desktop.start()
    first = start_item(program)
    first.stdin.write("UPDATE ⚙ Background jobs — 12 queued\n".encode())
    desktop.wait(lambda: any(name == "Ready" for _, name, _ in desktop.signals))
    owner = desktop.items[0][0]
    first.send_signal(signal.SIGHUP)
    first.stdin.close()
    desktop.wait(lambda: (owner, "XAyatanaNewLabel", ("Refreshing…", "")) in desktop.signals)
    time.sleep(0.3)
    assert first.poll() is None, "the item left before its successor came"
    second = start_item(program)
    second.stdin.write("UPDATE ⚙ Background jobs — 1 queued\n".encode())
    assert first.wait(timeout=3) == 0
    second.stdin.write(b"QUIT\n")
    assert second.wait(timeout=3) == 0
    print(None)


def stops_test_copies(desktop, program):
    """Stop native and older Python copies that a test leaked, and nothing else.

    Parameters: desktop - stand-in taskbar; program - item to run.
    Returns: None.
    """
    print(f"desktop={desktop} program={program}")
    live = start_item(program)
    live.stdin.write(b"UPDATE x\n")
    desktop.wait(lambda: any(name == "Ready" for _, name, _ in desktop.signals))
    marker = {"PYTEST_CURRENT_TEST": "tests/test_example.py::test_it (call)"}
    notes = Path("src/notes")
    notes.mkdir(parents=True)
    (notes / "job_indicator_helper.py").write_text(_OLD_HELPER, encoding="utf-8")
    command = [sys.executable, "-m", "src.notes.job_indicator_helper"]
    for settings, stopped in (({}, False), (marker, True)):
        native = start_item(program, **settings)
        native.stdin.write(b"UPDATE x\n")
        python = subprocess.Popen(command, env={**os.environ, **settings}, stdout=subprocess.PIPE)
        for copy in (native, python):
            if stopped:
                assert copy.wait(timeout=5) == -signal.SIGTERM
        if not stopped:
            python.stdout.readline()
            time.sleep(0.3)
            assert native.poll() is None and python.poll() is None, "a copy outside pytest was stopped"
            native.kill()
            python.kill()
    assert live.poll() is None, "the live item stopped itself"
    live.kill()
    print(None)


if __name__ == "__main__":
    globals()[sys.argv[1]](Desktop(), sys.argv[2])
