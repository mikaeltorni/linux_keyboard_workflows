"""Stubbed public installer checks for the core 7z archive dependency."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess


COMPONENT_DEFAULTS = [
    ("sequence_overlay", "on"),
    ("sound_effects", "on"),
    ("kitty_overlays", "on"),
    ("notes_overlay", "on"),
    ("deadline_notifications", "on"),
    ("git_notes", "off"),
    ("notes_auto_commit", "off"),
    ("notes_auto_push", "on"),
    ("notes_auto_pull", "on"),
    ("name_transformer", "on"),
    ("api_commands", "on"),
    ("devbuild", "off"),
    ("key_logging", "off"),
]

CONFIGURE_SCRIPT = r'''
source "$1"
set +e
set -uo pipefail
TARGET_HOME="$2"
TARGET_USER="archive-test"
PA_FEATURE_FLAGS_DIR="$2/config"
PA_FEATURE_FLAGS_FILE="$2/config/enabled_features"
ISC_RECEIPT_DIR="$2/receipts"
CALL_LOG="$2/calls"
APT_LOG="$2/apt"
DPKG_LOG="$2/dpkg"
TARGET_LOG="$2/target"
: > "$CALL_LOG"
: > "$APT_LOG"
: > "$DPKG_LOG"
: > "$TARGET_LOG"
TARGET_7Z_STATUS="$3"
DPKG_STATUS="$4"
ROOT_STATUS="$5"
APT_STATUS="$6"
RUNS="$7"
SECOND_TARGET_STATUS="$8"
configure_review_monitor_setting() { :; }
install_pa_command() {
  printf 'install_pa_command\n' >> "$CALL_LOG"
  return 0
}
run_as_target() {
  case "$*" in
    *"command -v 7z"*)
      printf 'target_7z\n' >> "$CALL_LOG"
      printf '%s\n' "$*" >> "$TARGET_LOG"
      return "$TARGET_7Z_STATUS"
      ;;
    *"command -v pa"*)
      printf 'pa_check\n' >> "$CALL_LOG"
      return 0
      ;;
    *install_tmux_autostart.sh*)
      printf 'tmux_autostart\n' >> "$CALL_LOG"
      return 0
      ;;
    *)
      printf 'target_other\n' >> "$CALL_LOG"
      return 0
      ;;
  esac
}
dpkg() {
  printf 'dpkg %s\n' "$*" >> "$DPKG_LOG"
  return "$DPKG_STATUS"
}
is_root() { return "$ROOT_STATUS"; }
apt-get() {
  printf 'DEBIAN_FRONTEND=%s %s\n' "${DEBIAN_FRONTEND:-}" "$*" >> "$APT_LOG"
  return "$APT_STATUS"
}
FIRST_RESULT=0
SECOND_RESULT=0
configure_user_setup
FIRST_RESULT=$?
if [ "$RUNS" -eq 2 ]; then
  TARGET_7Z_STATUS="$SECOND_TARGET_STATUS"
  configure_user_setup
  SECOND_RESULT=$?
fi
printf 'RESULTS=%s,%s\n' "$FIRST_RESULT" "$SECOND_RESULT"
printf 'SUDO_STEPS=%s\n' "${SUDO_REQUIRED_STEPS[*]-}"
report_sudo_required
if [ "$FIRST_RESULT" -ne 0 ]; then
  exit "$FIRST_RESULT"
fi
exit "$SECOND_RESULT"
'''

UNINSTALL_SCRIPT = r'''
source "$1"
set +e
set -uo pipefail
TARGET_HOME="$2"
PA_KEY_LOGGING_CONFIG="$2/key-logging.conf"
PA_FEATURE_FLAGS_DIR="$2/config"
PA_FEATURE_FLAGS_FILE="$2/config/enabled_features"
ISC_RECEIPT_DIR="$2/receipts"
APT_LOG="$2/apt"
: > "$APT_LOG"
run_as_target() { "$@"; }
restart_phrase_automation_service() { :; }
apt() { printf 'apt %s\n' "$*" >> "$APT_LOG"; return 99; }
apt-get() { printf 'apt-get %s\n' "$*" >> "$APT_LOG"; return 99; }
dpkg() { printf 'dpkg %s\n' "$*" >> "$APT_LOG"; return 99; }
component_main --uninstall key_logging
RESULT=$?
printf 'RESULT=%s\n' "$RESULT"
exit "$RESULT"
'''


def _run_installer_script(tmp_path, script, arguments):
    """Run an installer shell scenario with isolated files and stubbed effects.

    Parameters: tmp_path - isolated test directory; script - shell body to execute; arguments - positional values after the installer and temporary paths.
    Returns: return code, captured output, and stub log contents.
    """
    print(f"tmp_path={tmp_path} script_sha256={hashlib.sha256(script.encode()).hexdigest()} arguments={arguments}")
    project = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(tmp_path),
            "XDG_CONFIG_HOME": str(tmp_path / "config"),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
            "XDG_RUNTIME_DIR": str(tmp_path),
            "ISC_RECEIPT_DIR": str(tmp_path / "receipts"),
        }
    )
    completed = subprocess.run(
        ["bash", "-c", script, "archive-test", str(project / "install.sh"), str(tmp_path), *map(str, arguments)],
        cwd=project,
        env=env,
        text=True,
        capture_output=True,
        timeout=30,
    )
    result = {
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    for name in ("calls", "apt", "dpkg", "target"):
        path = tmp_path / name
        result[name] = path.read_text(encoding="utf-8") if path.is_file() else ""
    print(result)
    return result


def _run_configure_user_setup(tmp_path, target_status, dpkg_status, root_status, apt_status, runs=1, second_target_status=None):
    """Exercise configure_user_setup with controlled target, dpkg, root, and apt results.

    Parameters: tmp_path - isolated test directory; target_status - target-user 7z lookup status; dpkg_status - p7zip-full query status; root_status - is_root status; apt_status - stub apt-get status; runs - configure call count; second_target_status - optional second-run 7z status.
    Returns: the isolated configure_user_setup result and stub logs.
    """
    print(f"tmp_path={tmp_path} target_status={target_status} dpkg_status={dpkg_status} root_status={root_status} apt_status={apt_status} runs={runs} second_target_status={second_target_status}")
    if second_target_status is None:
        second_target_status = target_status
    result = _run_installer_script(
        tmp_path,
        CONFIGURE_SCRIPT,
        [target_status, dpkg_status, root_status, apt_status, runs, second_target_status],
    )
    print(result)
    return result


def test_archive_present_and_rerun_require_no_package_effects(tmp_path):
    """Target-user 7z presence must avoid apt, dpkg, and duplicate sudo notes.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 0, 1, 0, 0, runs=2)
    assert result["returncode"] == 0, result
    assert result["calls"].count("target_7z") == 2, result
    assert "bash -c" in result["target"] and "command -v 7z" in result["target"], result
    assert result["apt"] == "" and result["dpkg"] == "", result
    assert "SUDO_STEPS=\n" in result["stdout"], result
    print(None)


def test_archive_root_installs_only_p7zip_full_and_rerun_is_idempotent(tmp_path):
    """A root missing-package run must install once with the existing apt contract.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 1, 1, 0, 0, runs=2, second_target_status=0)
    assert result["returncode"] == 0, result
    assert result["apt"].splitlines() == [
        "DEBIAN_FRONTEND=noninteractive install -y --no-install-recommends p7zip-full"
    ], result
    assert result["calls"].count("target_7z") == 2, result
    assert "SUDO_STEPS=\n" in result["stdout"], result
    installer = (Path(__file__).resolve().parents[1] / "install.sh").read_text(encoding="utf-8")
    assert 'install_apt_packages "pa fast-archive commands" p7zip-full' in installer
    print(None)


def test_archive_non_root_records_exact_manual_step_and_continues(tmp_path):
    """A non-root missing package must degrade gracefully with one exact sudo note.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 1, 1, 1, 0)
    assert result["returncode"] == 0, result
    assert result["apt"] == "", result
    assert "SUDO_STEPS=apt install p7zip-full (pa fast-archive commands)\n" in result["stdout"], result
    assert "SKIP (requires sudo): apt install p7zip-full (pa fast-archive commands)" in result["stdout"], result
    assert "Apply them with: sudo bash install.sh" in result["stdout"], result
    assert result["calls"].splitlines()[-1] == "tmux_autostart", result
    print(None)


def test_archive_package_present_without_target_binary_warns_without_reinstall(tmp_path):
    """A dpkg-present but target-PATH-absent package must warn without reinstalling.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 1, 0, 0, 0)
    assert result["returncode"] == 0, result
    assert "WARN: p7zip-full is installed, but 7z is not on PATH for user archive-test; fix the user's PATH or package installation" in result["stdout"], result
    assert result["apt"] == "", result
    assert result["dpkg"].splitlines() == ["dpkg -s p7zip-full"], result
    assert "SUDO_STEPS=\n" in result["stdout"], result
    print(None)


def test_archive_apt_failure_uses_existing_warning_and_continues(tmp_path):
    """An apt failure must retain the helper warning and graceful continuation.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 1, 1, 0, 1)
    assert result["returncode"] == 0, result
    assert "WARN: pa fast-archive commands package install failed — feature may degrade at runtime" in result["stdout"], result
    assert result["apt"].splitlines() == [
        "DEBIAN_FRONTEND=noninteractive install -y --no-install-recommends p7zip-full"
    ], result
    assert result["calls"].splitlines()[-1] == "tmux_autostart", result
    assert "SUDO_STEPS=\n" in result["stdout"], result
    print(None)


def test_archive_dependency_runs_immediately_after_pa_install(tmp_path):
    """The target-user dependency check must directly follow install_pa_command.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_configure_user_setup(tmp_path, 0, 1, 0, 0)
    assert result["returncode"] == 0, result
    calls = result["calls"].splitlines()
    index = calls.index("install_pa_command")
    assert calls[index:index + 3] == ["install_pa_command", "target_7z", "pa_check"], result
    print(None)


def test_archive_component_listing_and_defaults_remain_unchanged():
    """The core dependency must not alter the 13 optional IDs, defaults, or listing.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    project = Path(__file__).resolve().parents[1]
    completed = subprocess.run(
        ["bash", "install.sh", "--list-components"],
        cwd=project,
        text=True,
        capture_output=True,
        timeout=30,
    )
    print({"returncode": completed.returncode, "stdout": completed.stdout, "stderr": completed.stderr})
    assert completed.returncode == 0, completed
    listed = [line.split("\t", 1)[0] for line in completed.stdout.splitlines()]
    manifest = (project / "installer/components.sh").read_text(encoding="utf-8")
    pairs = re.findall(r'^\s*"([^"|]+)\|[^"|]*\|(on|off)\|', manifest, re.MULTILINE)
    assert pairs == COMPONENT_DEFAULTS
    assert listed == [component_id for component_id, _ in COMPONENT_DEFAULTS]
    print(None)


def test_archive_uninstall_never_removes_p7zip_full(tmp_path):
    """Public component uninstall and all uninstall bodies must leave p7zip-full installed.

    Parameters: tmp_path - isolated test directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    result = _run_installer_script(tmp_path, UNINSTALL_SCRIPT, [])
    assert result["returncode"] == 0, result
    assert result["apt"] == "", result
    installer = (Path(__file__).resolve().parents[1] / "install.sh").read_text(encoding="utf-8")
    bodies = re.findall(r"(?ms)^uninstall_[A-Za-z0-9_]*\(\)\s*\{.*?\}", installer)
    assert len(bodies) >= 13
    assert all("p7zip-full" not in body for body in bodies)
    print(None)
