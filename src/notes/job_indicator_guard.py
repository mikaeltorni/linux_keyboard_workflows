"""Stop jobs indicators that test runs in any checkout start on the live desktop."""

import os
import signal
from pathlib import Path

from gi.repository import Gio, GLib

_BUS = "org.freedesktop.DBus"
_HELPER_ARGUMENTS = [b"-m", b"src.notes.job_indicator_helper"]


def is_test_indicator(pid: int) -> bool:
    """Recognize a jobs helper that pytest launched.

    Parameters: pid - process to inspect.
    Returns: whether it runs the helper module with pytest's marker in its environment.
    """
    print(f"pid={pid}")
    process = Path("/proc") / str(pid)
    try:
        arguments = (process / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        environment = (process / "environ").read_bytes().split(b"\0")
    except OSError:
        print(False)
        return False
    result = arguments[1:] == _HELPER_ARGUMENTS and any(
        entry.startswith(b"PYTEST_CURRENT_TEST=") for entry in environment
    )
    print(result)
    return result


def stop_test_indicator(pid: int) -> None:
    """Terminate a process only if it is a test-launched jobs helper.

    Parameters: pid - process that just joined the session bus.
    Returns: None.
    """
    print(f"pid={pid}")
    try:
        # Hold the process before inspecting it, so a reused pid is never signalled.
        handle = os.pidfd_open(pid)
    except OSError:
        print(None)
        return
    try:
        if is_test_indicator(pid):
            signal.pidfd_send_signal(handle, signal.SIGTERM)
    except ProcessLookupError:
        pass
    finally:
        os.close(handle)
    print(None)


def watch_test_indicators() -> Gio.DBusConnection | None:
    """Check each new bus connection before it can register a taskbar icon.

    Checkouts older than the test isolation still start real helpers. Watching
    from the live helper covers them without changing those checkouts.

    Parameters: none.
    Returns: the watched connection, which the caller must keep because Gio
        holds it weakly and drops the watch with it; None without a bus.
    """
    print("parameters=none")

    def on_owner_changed(bus, _sender, _path, _interface, _signal, parameters):
        """Inspect the process behind a new unique bus name.

        Parameters: bus - session bus; _sender, _path, _interface, _signal - unused
            signal details; parameters - name with its old and new owner.
        Returns: None.
        """
        name, _, owner = parameters.unpack()
        print(f"bus={bus} name={name} owner={owner}")
        if name.startswith(":") and owner:
            try:
                reply = bus.call_sync(
                    _BUS, "/org/freedesktop/DBus", _BUS, "GetConnectionUnixProcessID",
                    GLib.Variant("(s)", (name,)), None, Gio.DBusCallFlags.NONE, 1000, None,
                )
            except GLib.Error:
                # Short-lived clients often disconnect before the lookup.
                print(None)
                return
            stop_test_indicator(reply.unpack()[0])
        print(None)

    try:
        connection = Gio.bus_get_sync(Gio.BusType.SESSION)
        connection.signal_subscribe(
            _BUS, _BUS, "NameOwnerChanged", "/org/freedesktop/DBus", None,
            Gio.DBusSignalFlags.NONE, on_owner_changed,
        )
    except GLib.Error as error:
        print(f"error={error}")
        print(None)
        return None
    print(connection)
    return connection
