"""Tests for the suite-wide guard that blocks real GUI editor launches.

The notes suite once resolved ``xdotool`` to the VS Code CLI through a blanket
``shutil.which`` stub and ran ``code get_desktop`` for real, opening a window and
leaving a phantom untitled tab behind. The autouse ``block_gui_editor_launches``
fixture in ``conftest`` turns that class of mistake into a visible failure.
"""

from __future__ import annotations

import subprocess

import pytest


def test_gui_editor_launch_is_blocked():
    """The exact historical regression must now fail instead of opening a window."""
    with pytest.raises(AssertionError, match="GUI editor"):
        subprocess.run(["/usr/bin/code", "get_desktop"], check=False)


def test_gui_editor_popen_is_blocked():
    """``Popen`` is guarded too, not just the ``run`` convenience wrapper."""
    with pytest.raises(AssertionError, match="GUI editor"):
        subprocess.Popen(["cursor", "some-file"])


def test_ordinary_subprocess_still_runs():
    """Non-editor commands pass through the guard untouched."""
    result = subprocess.run(["true"], check=False)
    assert result.returncode == 0


@pytest.mark.parametrize("argv", [
    ["xrandr", "--current", "--query"],
    ["/usr/bin/xrandr", "--current", "--listmonitors"],
])
def test_real_monitor_probes_are_blocked(argv):
    """Even a read-only monitor enumeration can stall the physical desktop."""
    with pytest.raises(AssertionError, match="desktop probe"):
        subprocess.run(argv, check=False)
