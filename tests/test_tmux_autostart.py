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


def _autostart_fixture(tmp_path):
    """Build an isolated HOME + fake systemctl and return the launch inputs.

    Parameters: tmp_path - pytest fixture directory.
    Returns: (linked worktree path, fake home path, base environment dict).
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
    _run_git(primary, "worktree", "add", "-b", "fix/test-review-monitor", str(linked))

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
    env.pop("PHRASE_AUTOMATION_REVIEW_MONITOR", None)
    print((linked, home, env))
    return linked, home, env


def _run_autostart(linked, env, review_monitor):
    """Run install_tmux_autostart.sh with one review-monitor value.

    Parameters: linked - fixture worktree path; env - base environment dict;
        review_monitor - value for PHRASE_AUTOMATION_REVIEW_MONITOR, or None to
        leave it unset.
    Returns: None.
    """
    print(f"linked={linked} review_monitor={review_monitor!r}")
    run_env = dict(env)
    if review_monitor is None:
        run_env.pop("PHRASE_AUTOMATION_REVIEW_MONITOR", None)
    else:
        run_env["PHRASE_AUTOMATION_REVIEW_MONITOR"] = review_monitor
    subprocess.run(
        ["bash", str(linked / "src" / "install_tmux_autostart.sh")],
        check=True,
        env=run_env,
        capture_output=True,
        text=True,
    )
    print(None)


def test_service_unit_loads_user_editable_env_file(tmp_path):
    """The unit loads ~/.config/phrase-automation/env and the installer saves the choice.

    Parameters: tmp_path - pytest fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    linked, home, env = _autostart_fixture(tmp_path)
    config_dir = home / ".config/phrase-automation"
    config_dir.mkdir(parents=True)
    (config_dir / "env").write_text("PHRASE_AUTOMATION_DEBUG=1\n", encoding="utf-8")

    _run_autostart(linked, env, "primary")

    unit = (home / ".config/systemd/user/phrase-automation-tmux.service").read_text(
        encoding="utf-8"
    )
    assert "EnvironmentFile=-%h/.config/phrase-automation/env" in unit
    env_text = (config_dir / "env").read_text(encoding="utf-8")
    assert "PHRASE_AUTOMATION_DEBUG=1\n" in env_text
    assert env_text.count("PHRASE_AUTOMATION_REVIEW_MONITOR=primary\n") == 1
    print(env_text)


def test_review_monitor_env_updates_in_place_on_rerun(tmp_path):
    """Re-running the installer with a new value rewrites the single key.

    Parameters: tmp_path - pytest fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    linked, home, env = _autostart_fixture(tmp_path)
    _run_autostart(linked, env, "primary")
    _run_autostart(linked, env, "vertical")
    env_text = (home / ".config/phrase-automation/env").read_text(encoding="utf-8")
    assert "PHRASE_AUTOMATION_REVIEW_MONITOR=vertical\n" in env_text
    assert "PHRASE_AUTOMATION_REVIEW_MONITOR=primary" not in env_text
    assert env_text.count("PHRASE_AUTOMATION_REVIEW_MONITOR=") == 1
    print(env_text)


def test_invalid_review_monitor_value_is_ignored(tmp_path):
    """An invalid value installs cleanly but writes no review-monitor key.

    Parameters: tmp_path - pytest fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    linked, home, env = _autostart_fixture(tmp_path)
    _run_autostart(linked, env, "sideways")
    env_file = home / ".config/phrase-automation/env"
    assert not env_file.exists() or "PHRASE_AUTOMATION_REVIEW_MONITOR" not in env_file.read_text(
        encoding="utf-8"
    )
    unit = (home / ".config/systemd/user/phrase-automation-tmux.service").read_text(
        encoding="utf-8"
    )
    assert "EnvironmentFile=-%h/.config/phrase-automation/env" in unit
    print("ok")


def test_unset_review_monitor_leaves_env_file_untouched(tmp_path):
    """Without the variable the installer creates no env file entry.

    Parameters: tmp_path - pytest fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    linked, home, env = _autostart_fixture(tmp_path)
    _run_autostart(linked, env, None)
    env_file = home / ".config/phrase-automation/env"
    assert not env_file.exists() or "PHRASE_AUTOMATION_REVIEW_MONITOR" not in env_file.read_text(
        encoding="utf-8"
    )
    print("ok")


def test_review_installer_default_and_override():
    """Exercise the installer's unattended choice and explicit override.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    for value, expected in [("", "vertical"), ("primary", "primary"), ("vertical", "vertical")]:
        result = subprocess.run(
            ["bash", "-c", 'source ./install.sh; configure_review_monitor_setting; echo "$PHRASE_AUTOMATION_REVIEW_MONITOR"'],
            cwd=PROJECT_ROOT, env={**os.environ, "PHRASE_AUTOMATION_REVIEW_MONITOR": value},
            start_new_session=True, capture_output=True, text=True, check=True,
        )
        assert result.stdout.splitlines()[-1] == expected, value
    print(None)
