"""Stubbed public installer checks for notes editor handoff warnings."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess

import pytest

WARNING = (
    "WARN: neither grok-build nor cursor was found on PATH — code review remains "
    "available, but Enter/E editor handoff will fail until one is installed"
)

CONFIGURE_SCRIPT = r'''
source "$1"
set -uo pipefail
TARGET_HOME="$2"
msg() { printf '%s\n' "$*"; }
install_overlay_packages() { :; }
install_apt_packages() { :; }
configure_notes_workspaces() { :; }
record_feature() { :; }
_isc_mark_installed() { :; }
run_as_target() { "$@"; }
PATH="$2/bin"
configure_notes_overlay
'''


def _run_configure_notes_overlay(tmp_path, present):
    """Call the real notes configurator with isolated files and stubbed effects.

    Parameters: tmp_path - isolated test directory; present - editor commands to place on PATH.
    Returns: the captured configurator process.
    """
    print(f"tmp_path={tmp_path}, present={present}")
    project = Path(__file__).resolve().parents[1]
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in ("code", "kitty-terminal-description", *present):
        executable = bin_dir / name
        executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        executable.chmod(0o755)
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "ACC_DIR": os.environ.get("ACC_DIR", ""),
            "KBW_NOTES_FILE": str(tmp_path / "notes.json"),
        }
    )
    result = subprocess.run(
        ["bash", "-c", CONFIGURE_SCRIPT, "editor-test", str(project / "install.sh"), str(tmp_path)],
        cwd=project,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )
    print({"returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr})
    return result


@pytest.mark.parametrize(
    ("present", "expected_lines"),
    [
        (("grok-build",), []),
        (("cursor",), []),
        (("grok-build", "cursor"), []),
        ((), [WARNING]),
    ],
)
def test_editor_warning_requires_both_editors_to_be_absent(tmp_path, present, expected_lines):
    """Warn exactly once only when neither supported editor is available.

    Parameters: tmp_path - isolated test directory; present - editor commands on PATH;
        expected_lines - required editor-handoff warning lines.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, present={present}, expected_lines={expected_lines}")
    result = _run_configure_notes_overlay(tmp_path, present)
    assert result.returncode == 0, result.stderr
    editor_lines = [line for line in result.stdout.splitlines() if "editor handoff" in line]
    assert editor_lines == expected_lines
    print(None)
