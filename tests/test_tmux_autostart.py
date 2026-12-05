"""Regression tests for the persistent tmux user-service installer."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_FILES = (
    "install_tmux_autostart.sh",
    "logging.sh",
    "phrase_automation_tmux_runner.sh",
    "phrase_automation_tmux_supervisor.sh",
)


def test_runner_keeps_overlay_protocol_debugging_opt_in():
    """Normal service startup must not create a high-volume overlay trace."""
    runner = (PROJECT_ROOT / "src" / "phrase_automation_tmux_runner.sh").read_text(
        encoding="utf-8"
    )

    assert 'PHRASE_AUTOMATION_OVERLAY_DEBUG:-' in runner
    assert 'export PHRASE_AUTOMATION_OVERLAY_DEBUG="${LOG_DIR}/overlay_debug.log"' not in runner


def _run_git(repo: Path, *args: str) -> None:
    """Run one deterministic Git setup command for the installer fixture."""
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def test_installer_pins_reboot_service_to_primary_checkout_from_worktree(tmp_path):
    """Install the persistent service and shared recorder from a worktree.

    Parameters: tmp_path - isolated fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    primary = tmp_path / "phrase_automation"
    source_dir = primary / "src"
    source_dir.mkdir(parents=True)
    for filename in RUNTIME_FILES:
        shutil.copy2(PROJECT_ROOT / "src" / filename, source_dir / filename)

    _run_git(primary, "init", "-b", "master")
    _run_git(primary, "config", "user.name", "Phrase Automation Test")
    _run_git(primary, "config", "user.email", "phrase-test@example.invalid")
    _run_git(primary, "add", "src")
    _run_git(primary, "commit", "-m", "test fixture")

    linked = tmp_path / "feature-worktree"
    _run_git(primary, "worktree", "add", "-b", "fix/test-runtime-pin", str(linked))

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    for command in ("loginctl", "systemctl"):
        executable = fake_bin / command
        executable.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        executable.chmod(0o755)

    framework = tmp_path / "framework"
    framework.mkdir()
    recorder = framework / "tmux_background_output.py"
    recorder.write_text("#!/usr/bin/env python3\nprint(\"fixture recorder\")\n")
    home = tmp_path / "home"
    home.mkdir()
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "ISC_COMPONENT_LIB_DIR": str(framework),
            "PATH": f"{fake_bin}:{env['PATH']}",
            "PHRASE_AUTOMATION_PROJECT_DIR": str(linked),
            "PHRASE_AUTOMATION_TMUX_SESSION": "phrase_automation_test",
        }
    )
    subprocess.run(
        ["bash", str(linked / "src" / "install_tmux_autostart.sh")],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    unit = (home / ".config/systemd/user/phrase-automation-tmux.service").read_text(
        encoding="utf-8"
    )
    assert f"PHRASE_AUTOMATION_PROJECT_DIR={primary}" in unit
    expected_exec = (
        f"ExecStart=/usr/bin/env bash "
        f"{primary}/src/phrase_automation_tmux_supervisor.sh"
    )
    assert expected_exec in unit
    assert str(linked) not in unit

    installed = home / ".local/bin/tmux-background-output"
    assert installed.read_bytes() == recorder.read_bytes()
    assert os.access(installed, os.X_OK)
    print(None)
