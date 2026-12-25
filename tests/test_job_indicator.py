"""Public behavior of the native taskbar item, checked on a private session bus.

No desktop is involved: a stand-in taskbar runs beside the item on its own bus.
"""

import os
from pathlib import Path
from shutil import which
import subprocess

import pytest

_PYTHON = "/usr/bin/python3"
_SCENARIOS = Path(__file__).with_name("job_indicator_desktop.py")


@pytest.mark.parametrize("scenario", ["publishes", "hands_over", "stops_test_copies"])
def test_job_indicator(tmp_path, scenario):
    """Run one scenario with a private bus and the freshly built item.

    Parameters: tmp_path - isolated home folder; scenario - function to run.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} scenario={scenario}")
    from tests.native_tools import tool

    has_gi = subprocess.run([_PYTHON, "-c", "import gi"], capture_output=True).returncode == 0
    if not which("dbus-run-session") or not has_gi:
        pytest.skip("needs dbus-run-session and python3-gi")
    environment = {
        "PATH": os.environ["PATH"], "HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path),
        "DISPLAY": ":none", "GIO_USE_VFS": "local",
    }
    result = subprocess.run(
        ["dbus-run-session", "--", _PYTHON, str(_SCENARIOS), scenario, str(tool("kbw-job-indicator"))],
        env=environment, cwd=tmp_path, capture_output=True, text=True, timeout=40,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    print(None)


@pytest.mark.parametrize("display, expected", [("", 0), (":none", 1)])
def test_job_indicator_without_a_desktop(tmp_path, display, expected):
    """Leave quietly without a display and explain a missing session bus.

    Parameters: tmp_path - isolated home folder; display - display name; expected - exit status.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} display={display} expected={expected}")
    from tests.native_tools import tool

    result = subprocess.run(
        [str(tool("kbw-job-indicator"))], input="UPDATE x\n", text=True, capture_output=True, timeout=10,
        env={"DISPLAY": display, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={tmp_path}/missing"},
    )
    assert result.returncode == expected, result.stderr
    assert ("kbw-job-indicator:" in result.stderr) == bool(expected)
    print(None)
