#!/usr/bin/env python3
"""Tests for the INPUT_PERMISSIONS option in src/configure_input_permissions.sh.

Components:
  - test_input_permissions_default_installs_udev_rule(): unset/on writes the rule and runs the steps.
  - test_input_permissions_off_skips_with_warning(): off changes nothing and warns about interception.
  - test_input_permissions_invalid_rejected(): bad values exit non-zero without changes.
  - test_require_root_gates_every_mode(): non-root is always rejected, even with off/invalid.
  - test_script_keeps_require_root_first_and_rule_intact(): source-level contract checks.

Usage:
  python3 -m pytest tests/test_input_permissions_option.py
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
SCRIPT = ROOT_DIR / "src" / "configure_input_permissions.sh"

#: System commands the script may call; stubbed so tests never mutate the host.
STUB_COMMANDS = (
    "id",
    "groupadd",
    "usermod",
    "getent",
    "modprobe",
    "udevadm",
    "setfacl",
    "chgrp",
    "chmod",
)

STUB_BODY = """#!/usr/bin/env bash
printf '%s %s\\n' "$(basename "$0")" "$*" >> "$STUB_LOG"
name="$(basename "$0")"
if [ "$name" = "id" ]; then printf '%s\\n' "${STUB_ID_U:-0}"; exit 0; fi
if [ "$name" = "getent" ]; then exit 1; fi
exit 0
"""


@pytest.fixture
def stub_env(tmp_path):
    """Create stub executables that log invocations instead of mutating the system.

    Parameters: tmp_path - pytest temporary directory.
    Returns: Dict with the subprocess env plus the call-log and rule-file paths.
    """
    print(f"tmp_path={tmp_path}")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in STUB_COMMANDS:
        path = bin_dir / name
        path.write_text(STUB_BODY, encoding="utf-8")
        path.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:{env['PATH']}"
    env["STUB_LOG"] = str(log)
    env["RULE_PATH"] = str(tmp_path / "99-test-input.rules")
    env.pop("INPUT_PERMISSIONS", None)
    print(f"PATH={env['PATH']} RULE_PATH={env['RULE_PATH']}")
    return {"env": env, "log": log, "rule": tmp_path / "99-test-input.rules"}


def _run_script(stub_env, value=None, uid="0"):
    """Run configure_input_permissions.sh with stubbed system commands.

    Parameters: stub_env - the stub_env fixture dict; value - INPUT_PERMISSIONS value (None = unset); uid - stubbed id -u output.
    Returns: The completed subprocess of the script run.
    """
    print(f"value={value!r} uid={uid}")
    env = dict(stub_env["env"])
    if value is not None:
        env["INPUT_PERMISSIONS"] = value
    env["STUB_ID_U"] = uid
    proc = subprocess.run(
        ["bash", str(SCRIPT), "test-user"],
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    print(proc.returncode)
    print(proc.stdout)
    print(proc.stderr)
    return proc


def _calls(stub_env) -> list[str]:
    """Return the logged stub invocations.

    Parameters: stub_env - the stub_env fixture dict.
    Returns: List of logged "command args" lines (empty when nothing ran).
    """
    print("parameters=stub_env")
    log = stub_env["log"]
    if not log.exists():
        print("[]")
        return []
    lines = log.read_text(encoding="utf-8").splitlines()
    print(lines)
    return lines


def _mutations(stub_env) -> list[str]:
    """Return logged stub invocations excluding the read-only `id -u` root probe.

    Parameters: stub_env - the stub_env fixture dict.
    Returns: List of logged mutating/provisioning command lines.
    """
    print("parameters=stub_env")
    lines = [line for line in _calls(stub_env) if not line.startswith("id ")]
    print(lines)
    return lines


@pytest.mark.parametrize("value", [None, "on", "ON"])
def test_input_permissions_default_installs_udev_rule(stub_env, value):
    """Default/on writes the udev rule and runs the group/udev/setfacl steps.

    Parameters: stub_env - stubbed environment fixture; value - INPUT_PERMISSIONS setting.
    Returns: None.
    """
    print(f"value={value!r}")
    proc = _run_script(stub_env, value=value)
    assert proc.returncode == 0, proc.stderr
    rule = stub_env["rule"].read_text(encoding="utf-8")
    assert 'KERNEL=="uinput"' in rule
    assert 'SUBSYSTEM=="input", KERNEL=="event*"' in rule
    assert "u:test-user:rw" in rule
    calls = _calls(stub_env)
    assert any(line.startswith("groupadd ") for line in calls), calls
    assert any(line.startswith("usermod ") and "test-user" in line for line in calls), calls
    assert any(line.startswith("udevadm ") for line in calls), calls
    print(None)


@pytest.mark.parametrize("value", ["off", "OFF"])
def test_input_permissions_off_skips_with_warning(stub_env, value):
    """off changes nothing and warns that input interception will not work.

    Parameters: stub_env - stubbed environment fixture; value - INPUT_PERMISSIONS setting.
    Returns: None.
    """
    print(f"value={value!r}")
    proc = _run_script(stub_env, value=value)
    assert proc.returncode == 0, proc.stderr
    assert not stub_env["rule"].exists()
    assert _mutations(stub_env) == []
    assert "WARNING" in proc.stderr
    assert "INPUT_PERMISSIONS=off" in proc.stderr
    assert "input interception" in proc.stderr
    assert "will NOT work" in proc.stderr
    print(None)


@pytest.mark.parametrize("value", ["bogus", "1", "yes", ""])
def test_input_permissions_invalid_rejected(stub_env, value):
    """Invalid values are rejected fail-closed: non-zero exit and nothing changed.

    Parameters: stub_env - stubbed environment fixture; value - INPUT_PERMISSIONS setting.
    Returns: None.
    """
    print(f"value={value!r}")
    proc = _run_script(stub_env, value=value)
    assert proc.returncode != 0
    assert not stub_env["rule"].exists()
    assert _mutations(stub_env) == []
    assert "ERROR" in proc.stderr
    assert "INPUT_PERMISSIONS" in proc.stderr
    assert 'must be "on" or "off"' in proc.stderr
    print(None)


@pytest.mark.parametrize("value", [None, "off", "bogus"])
def test_require_root_gates_every_mode(stub_env, value):
    """Non-root invocations are rejected in every mode because require_root gates first.

    Parameters: stub_env - stubbed environment fixture; value - INPUT_PERMISSIONS setting.
    Returns: None.
    """
    print(f"value={value!r}")
    proc = _run_script(stub_env, value=value, uid="1000")
    assert proc.returncode == 1
    assert "Please run with sudo" in proc.stdout + proc.stderr
    assert not stub_env["rule"].exists()
    assert _mutations(stub_env) == []
    print(None)


def test_script_keeps_require_root_first_and_rule_intact():
    """require_root still gates the entry point and the udev rule body is unchanged.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    source = SCRIPT.read_text(encoding="utf-8")
    body = source.split("configure_input_permissions() {", 1)[1]
    body = body[: body.index("\n}\n")]
    assert body.index("require_root") < body.index("configure_groups")
    assert 'KERNEL=="uinput"' in source
    assert 'SUBSYSTEM=="input", KERNEL=="event*"' in source
    print(None)
