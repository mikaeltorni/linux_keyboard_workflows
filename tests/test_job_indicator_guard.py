"""Check that the live jobs helper removes copies started by test runs."""

import os
import subprocess
import sys
from pathlib import Path
from shutil import which

import pytest

_ROOT = Path(__file__).resolve().parents[1]
# Same command line as a real helper, but it only joins the private bus.
_COPY = """
from gi.repository import Gio, GLib
connection = Gio.bus_get_sync(Gio.BusType.SESSION)
print("JOINED", flush=True)
GLib.MainLoop().run()
"""


def test_live_helper_stops_only_test_indicators(tmp_path):
    """Run the live helper beside copies on a private bus.

    Parameters: tmp_path - holds a stand-in for another checkout's helper.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    python = "/usr/bin/python3"
    if not which("dbus-run-session") or not Path(python).exists():
        pytest.skip("needs system Python and D-Bus")
    if subprocess.run([python, "-c", "import gi; gi.require_version('AyatanaAppIndicator3', '0.1')"]).returncode:
        pytest.skip("needs desktop GTK dependencies")
    notes = tmp_path / "src" / "notes"
    notes.mkdir(parents=True)
    (notes / "job_indicator_helper.py").write_text(_COPY)
    subprocess.run(["dbus-run-session", "--", python, __file__, str(tmp_path)], check=True, timeout=30)
    print(None)


def start_copy(checkout, test_name):
    """Start a stand-in helper from another checkout.

    Parameters: checkout - directory holding the stand-in; test_name - pytest marker or None.
    Returns: the process after it joined the bus.
    """
    print(f"checkout={checkout} test_name={test_name}")
    environment = {key: value for key, value in os.environ.items()
                   if key not in ("PYTEST_CURRENT_TEST", "PYTHONPATH")}
    if test_name:
        environment["PYTEST_CURRENT_TEST"] = test_name
    process = subprocess.Popen([sys.executable, "-m", "src.notes.job_indicator_helper"],
                               cwd=checkout, env=environment, stdout=subprocess.PIPE)
    process.stdout.readline()
    print(process)
    return process


if __name__ == "__main__":
    sys.path.insert(0, str(_ROOT))
    # The renderer stubs only GTK, so no icon reaches the desktop.
    from tests.test_job_indicator_reload import _RENDERER, expect_label

    children = []
    try:
        live = subprocess.Popen([sys.executable, "-u", "-c", _RENDERER, "0"], cwd=_ROOT,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        children.append(live)
        live.stdin.write("UPDATE Background jobs — 1 queued\n".encode())
        expect_label(live, "1 queued")
        ordinary = start_copy(sys.argv[1], None)
        children.append(ordinary)
        leaked = start_copy(sys.argv[1], "tests/test_example.py::test_builder (call)")
        children.append(leaked)
        assert leaked.wait(timeout=5) != 0
        assert ordinary.poll() is None, "a helper outside pytest was stopped"
        assert live.poll() is None, "the live helper stopped itself"
    finally:
        for child in children:
            if child.poll() is None:
                child.kill()
                child.wait()
