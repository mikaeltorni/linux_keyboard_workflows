"""Public clipboard checks with an isolated command path."""

import os
import shutil
import subprocess
import sys

import pytest

from src.output import ClipboardCommandExecutor, ClipboardManager


def test_platform_commands(tmp_path, monkeypatch, capfd):
    """Retry failed tools, skip detached kitty and transfer UTF-8 verbatim.
    Parameters: tmp_path - isolated fake commands; monkeypatch - environment overrides; capfd - captured diagnostics.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} capfd={capfd}")
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("TERM", "dumb")
    for key in ("KITTY_WINDOW_ID", "KITTY_LISTEN_ON", "KBW_CLIPBOARD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.chdir(tmp_path)
    for name in ("wl-paste", "wl-copy", "kitty", "xclip"):
        tool = tmp_path / name
        tool.write_text("""#!/bin/sh
echo "${0##*/} $*" >>calls
case "${0##*/} $*" in
  'xclip -selection clipboard -o') /bin/cat saved ;;
  'xclip -selection clipboard') /bin/cat >saved ;;
  *) exit 5 ;;
esac
""")
        tool.chmod(0o700)
    manager = ClipboardManager()
    value = "  O'Brien λ 📋\nline two  \n"
    assert manager.write_text(value)
    assert (tmp_path / "saved").read_text() == value
    assert manager.read_text() == value.strip()
    assert (tmp_path / "calls").read_text().splitlines() == [
        "wl-copy ", "wl-copy --primary", "xclip -selection clipboard",
        "wl-paste -n", "wl-paste ", "wl-paste -n --primary", "wl-paste --primary",
        "xclip -selection clipboard -o",
    ]
    monkeypatch.setenv("KBW_CLIPBOARD", "  override  ")
    assert manager.read_text() == "override"
    captured = capfd.readouterr()
    assert "O'Brien" not in captured.out + captured.err
    print(None)


def test_empty_and_failed_commands():
    """Distinguish successful empty text from timeout and nonzero exit.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    executor = ClipboardCommandExecutor()
    assert executor.read_command(["/bin/true"]) == ""
    assert executor.read_command(["/bin/false"]) is None
    assert not executor.write_command(["/bin/false"], "test")
    assert executor.read_command(["/bin/sleep", "5"]) is None
    print(None)


@pytest.mark.skipif(
    not all(shutil.which(name) for name in ("Xvfb", "xvfb-run", "xauth", "xclip")),
    reason="requires an isolated X11 server and clipboard owner",
)
def test_native_toolkit_clipboards():
    """Exercise native selection readers and writers on a disposable X display.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    environment = dict(os.environ, GDK_BACKEND="x11")
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"):
        environment.pop(key, None)
    script = r"""
import subprocess
from src.output.read_strategies import toolkit as readers
from src.output.write_strategies import toolkit as writers

sample = " O'Brien λ 📋\n[exit] $payload  "
subprocess.run(["xclip", "-selection", "clipboard"], input=sample, text=True,
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=3)
for reader in readers.build_strategies():
    assert reader.reader() == sample.strip(), reader.name
for writer in writers.build_strategies(sample):
    assert writer.writer(), writer.name
"""
    subprocess.run(
        ["xvfb-run", "-a", "-s", "-screen 0 1024x768x24 -extension GLX", sys.executable, "-c", script],
        env=environment, timeout=15, check=True,
    )
    print(None)
