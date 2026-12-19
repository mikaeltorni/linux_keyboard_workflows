"""Exercise the job indicator stdin protocol with a private session bus."""

import os
import select
import signal
import subprocess
import sys
from pathlib import Path
from shutil import which

import pytest


def test_jobs_survive_runner_reload():
    """Run the parent-loss and handoff sequence without a desktop notifier.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    python = "/usr/bin/python3"
    if not which("dbus-run-session") or not Path(python).exists():
        pytest.skip("needs system Python and D-Bus")
    if subprocess.run([python, "-c", "import gi; gi.require_version('AyatanaAppIndicator3', '0.1')"]).returncode:
        pytest.skip("needs desktop GTK dependencies")
    subprocess.run(["dbus-run-session", "--", python, __file__], check=True, timeout=15,
                   env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])})
    print(None)


# Run real GLib, stdin handling and bus ownership. Stub only the graphical surface.
_RENDERER = """
from unittest.mock import MagicMock
from src.notes import job_indicator_helper as jobs
loop = jobs.GLib.MainLoop()
jobs.Gtk.init_check = lambda: (True, [])
jobs.Gtk.main = loop.run
jobs.Gtk.main_quit = loop.quit
jobs.Gtk.Menu = MagicMock
jobs.Gtk.MenuItem = MagicMock()
jobs.AppIndicator.Indicator = MagicMock()
indicator = jobs.AppIndicator.Indicator.new.return_value
indicator.set_label.side_effect = lambda value, guide: print('LABEL', value, flush=True)
# Advance a simulated clock to the observed 49-second restart delay.
import sys
elapsed = int(sys.argv[1])
jobs.GLib.timeout_add_seconds = lambda delay, callback: jobs.GLib.timeout_add(
    1 if delay <= elapsed else 10000, callback
)
jobs.main()
"""


def expect_label(process, label):
    """Wait for the simulated tray to receive the requested frame.
    Parameters: process - live helper; label - expected public summary.
    Returns: None.
    """
    print(f"process={process} label={label}")
    while select.select([process.stdout], [], [], 3)[0]:
        line = process.stdout.readline()
        assert line, f"helper exited before {label}"
        if line.startswith(b"LABEL "):
            assert line.decode().strip() == "LABEL " + label
            print(None)
            return
    raise AssertionError(f"no frame for {label}")


if __name__ == "__main__":
    helpers = []
    try:
        for summary in ("12 queued · 20 failed", "1 queued", "2 queued"):
            elapsed = "180" if len(helpers) == 2 else "49"
            child = subprocess.Popen([sys.executable, "-u", "-c", _RENDERER, elapsed],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
            helpers.append(child)
            child.stdin.write(f"UPDATE Background jobs — {summary}\n".encode())
            expect_label(child, summary)
            if len(helpers) == 1:
                child.send_signal(signal.SIGHUP)
                child.stdin.close()
                expect_label(child, "Refreshing…")
                try:
                    child.wait(timeout=0.25)
                except subprocess.TimeoutExpired:
                    pass
                else:
                    raise AssertionError("indicator expired before the runner retry")
            elif len(helpers) == 2:
                assert helpers[0].wait(timeout=3) == 0
                child.stdin.write(b"HIDE\nQUIT\n")
                assert child.wait(timeout=3) == 0
            else:
                child.stdin.close()
                expect_label(child, "Refreshing…")
                assert child.wait(timeout=3) == 0
    finally:
        for child in helpers:
            if child.poll() is None:
                child.kill()
                child.wait()
