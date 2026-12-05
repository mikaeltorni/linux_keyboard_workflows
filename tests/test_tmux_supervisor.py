"""Regression tests for phrase_automation tmux supervisor resilience."""

from __future__ import annotations

import os
import signal
import shutil
import subprocess
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SUPERVISOR = PROJECT_ROOT / "src" / "phrase_automation_tmux_supervisor.sh"
RUNNER = PROJECT_ROOT / "src" / "phrase_automation_tmux_runner.sh"


def _write_fake_tmux(tmp_path: Path) -> Path:
    """Install isolated tmux and recorder doubles.

    Parameters: tmp_path - independent fixture directory.
    Returns: fake command directory.
    """
    print(f"tmp_path={tmp_path}")
    bin_dir = tmp_path / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    state = tmp_path / "tmux_state"
    command_log = tmp_path / "tmux_commands"
    fake_tmux = bin_dir / "tmux"
    fake_tmux.write_text(
        f"""#!/usr/bin/env bash
set -uo pipefail
STATE_FILE="{state}"
COMMAND_LOG="{command_log}"
touch "$STATE_FILE"

cmd="$1"
shift || true
printf '%s\\n' "$cmd $*" >>"$COMMAND_LOG"

case "$cmd" in
  has-session)
    if [ "${{FAKE_TMUX_SESSION_EXISTS:-1}}" = "1" ] || grep -qx session-created "$STATE_FILE" 2>/dev/null; then
      exit 0
    fi
    exit 1
    ;;
  new-session)
    echo session-created >>"$STATE_FILE"
    exit 0
    ;;
  new-window)
    if [ "${{FAKE_TMUX_FAIL_FIRST_NEW_WINDOW:-1}}" = "0" ]; then
      echo app-created >>"$STATE_FILE"
      exit 0
    fi
    if grep -qx new-window-failed "$STATE_FILE" 2>/dev/null; then
      echo app-created >>"$STATE_FILE"
      exit 0
    fi
    echo new-window-failed >>"$STATE_FILE"
    exit 1
    ;;
  list-windows)
    if [ "${{FAKE_TMUX_APP_EXISTS:-0}}" = "1" ] || grep -qx app-created "$STATE_FILE" 2>/dev/null; then
      printf '%s\\n' shell app
    else
      echo shell
    fi
    exit 0
    ;;
  show-environment)
    if [[ "$*" == *PHRASE_AUTOMATION_ACTIVE_WORKTREE* ]]; then
      if [ -n "${{FAKE_TMUX_ACTIVE_WORKTREE:-}}" ]; then
        echo "PHRASE_AUTOMATION_ACTIVE_WORKTREE=$FAKE_TMUX_ACTIVE_WORKTREE"
      fi
      exit 0
    fi
    if [ "${{FAKE_TMUX_PROJECT_DIR_UNSET:-0}}" = "1" ] \
      && ! grep -qx environment-updated "$STATE_FILE" 2>/dev/null; then
      exit 0
    fi
    if grep -qx environment-updated "$STATE_FILE" 2>/dev/null; then
      echo "PHRASE_AUTOMATION_PROJECT_DIR=$PHRASE_AUTOMATION_PROJECT_DIR"
    else
      echo "PHRASE_AUTOMATION_PROJECT_DIR=${{FAKE_TMUX_PROJECT_DIR:-$PHRASE_AUTOMATION_PROJECT_DIR}}"
    fi
    exit 0
    ;;
  set-environment)
    echo environment-updated >>"$STATE_FILE"
    exit 0
    ;;
  respawn-window)
    printf '%s' "${{!#}}" >"$STATE_FILE.pane-command"
    exit 0
    ;;
  display-message)
    if [ -n "${{FAKE_TMUX_PANE_COMMAND:-}}" ]; then
      printf '%s\n' "$FAKE_TMUX_PANE_COMMAND"
    elif [ -f "$STATE_FILE.pane-command" ]; then
      cat "$STATE_FILE.pane-command"
    fi
    exit 0
    ;;
  select-window)
    exit 0
    ;;
  kill-session)
    exit 0
    ;;
  *)
    exit 0
    ;;
esac
""",
        encoding="utf-8",
    )
    fake_tmux.chmod(0o755)
    recorder = bin_dir / "tmux-background-output"
    recorder.write_text(
        "#!/usr/bin/env bash\n"
        "set -eu\n"
        "shift\n"
        "while [ \"$1\" != -- ]; do\n"
        "  case \"$1\" in\n"
        "    --target) target=$2 ;;\n"
        "    --archive-dir) archive=$2 ;;\n"
        "    --cwd) cwd=$2 ;;\n"
        "  esac\n"
        "  shift 2\n"
        "done\n"
        "shift\n"
        "printf '%s\\n' \"archive $archive\" >> \"$HOME/tmux_commands\"\n"
        "tmux respawn-window -k -c \"$cwd\" -t \"$target\" \"$3\"\n",
        encoding="utf-8",
    )
    recorder.chmod(0o755)
    print(bin_dir)
    return bin_dir


def _supervisor_env(tmp_path: Path) -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(tmp_path),
            "PHRASE_AUTOMATION_PROJECT_DIR": str(tmp_path),
            "PHRASE_AUTOMATION_TMUX_CHECK_SECONDS": "1",
            "PHRASE_AUTOMATION_TMUX_SESSION": "phrase_automation_test",
        }
    )
    return env


def _runner_library_copy(tmp_path: Path) -> Path:
    """Copy the runner without its infinite-loop invocation for shell tests."""
    source = RUNNER.read_text(encoding="utf-8")
    library, separator, invocation = source.rpartition("\nrun_app_forever")
    assert separator and invocation.strip() == ""
    runner_copy = tmp_path / "runner.sh"
    runner_copy.write_text(f"{library}\n", encoding="utf-8")
    shutil.copy2(PROJECT_ROOT / "src" / "logging.sh", tmp_path / "logging.sh")
    return runner_copy


def test_runner_recovers_newest_mutter_xauthority_before_app_start(tmp_path):
    """A reboot-started runner must authenticate every X11 child process."""
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    stale_authority = runtime_dir / ".mutter-Xwaylandauth.stale"
    current_authority = runtime_dir / ".mutter-Xwaylandauth.current"
    stale_authority.write_text("stale", encoding="utf-8")
    current_authority.write_text("current", encoding="utf-8")
    os.utime(stale_authority, ns=(1_000_000_000, 1_000_000_000))
    os.utime(current_authority, ns=(2_000_000_000, 2_000_000_000))
    runner_copy = _runner_library_copy(tmp_path)
    env = os.environ.copy()
    env.update(
        {
            "PHRASE_AUTOMATION_PROJECT_DIR": str(tmp_path),
            "XDG_RUNTIME_DIR": str(runtime_dir),
        }
    )

    result = subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; unset XAUTHORITY; '
            'configure_x11_session_environment; printf "RESULT=%s\\n" "$XAUTHORITY"',
            "_",
            str(runner_copy),
        ],
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert f"RESULT={current_authority}" in result.stdout


def test_supervisor_survives_transient_tmux_new_window_failure(tmp_path):
    """A recoverable tmux error must not exit the shipped supervision loop."""
    _write_fake_tmux(tmp_path)
    env = _supervisor_env(tmp_path)
    log_file = tmp_path / ".log" / "phrase_automation_supervisor.log"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(3.5)
        assert proc.poll() is None, "supervisor exited early on transient tmux failure"
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    log_text = log_file.read_text(encoding="utf-8")
    assert "tmux new-window for 'app' failed" in log_text
    assert "will retry on next check" in log_text
    assert "Stop requested for tmux supervisor" in log_text


def test_supervisor_seeds_cold_session_before_starting_app(tmp_path):
    """Start one recorded app after seeding the canonical project path.

    Parameters: tmp_path - isolated fixture directory.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    _write_fake_tmux(tmp_path)
    env = _supervisor_env(tmp_path)
    env.update(
        {
            "FAKE_TMUX_SESSION_EXISTS": "0",
            "FAKE_TMUX_PROJECT_DIR_UNSET": "1",
            "FAKE_TMUX_FAIL_FIRST_NEW_WINDOW": "0",
        }
    )
    command_log = tmp_path / "tmux_commands"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    commands = command_log.read_text(encoding="utf-8").splitlines()
    environment_command = (
        "set-environment -t phrase_automation_test "
        f"PHRASE_AUTOMATION_PROJECT_DIR {tmp_path}"
    )
    app_commands = [line for line in commands if line.startswith("new-window ")]
    assert environment_command in commands
    assert len(app_commands) == 1
    assert f"-c {tmp_path}" in app_commands[0]
    launches = [line for line in commands if line.startswith("respawn-window ")]
    assert len(launches) == 1
    assert str(tmp_path / "src" / "phrase_automation_tmux_runner.sh") in launches[0]
    assert f"archive {tmp_path}/.log/scrollback/app" in commands
    assert commands.index(environment_command) < commands.index(app_commands[0])

    print(None)

def test_supervisor_repins_stale_tmux_project_and_respawns_app(tmp_path):
    """A long-lived tmux server must not relaunch an app from a stale worktree."""
    _write_fake_tmux(tmp_path)
    env = _supervisor_env(tmp_path)
    env["FAKE_TMUX_PROJECT_DIR"] = "/stale/worktree"
    env["FAKE_TMUX_APP_EXISTS"] = "1"
    command_log = tmp_path / "tmux_commands"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    commands = command_log.read_text(encoding="utf-8")
    assert (
        "set-environment -t phrase_automation_test "
        f"PHRASE_AUTOMATION_PROJECT_DIR {tmp_path}"
    ) in commands
    assert (
        f"respawn-window -k -c {tmp_path} -t phrase_automation_test:app"
    ) in commands
    log_text = (tmp_path / ".log" / "phrase_automation_supervisor.log").read_text(
        encoding="utf-8"
    )
    assert "Correcting stale tmux project directory '/stale/worktree'" in log_text


def test_supervisor_does_not_move_interceptor_to_active_worktree(tmp_path):
    """ACTIVE_WORKTREE is for launched prompts, not the desktop interceptor.

    Respawning main.py onto a worktree destroys uinput and starts NVIDIA's
    RandR hardware-probe loop. A selected worktree must stay in the tmux
    environment without moving the app window.
    """
    _write_fake_tmux(tmp_path)
    active_worktree = tmp_path / "feature-worktree"
    (active_worktree / "src").mkdir(parents=True)
    env = _supervisor_env(tmp_path)
    env["FAKE_TMUX_ACTIVE_WORKTREE"] = str(active_worktree)
    env["FAKE_TMUX_APP_EXISTS"] = "1"
    canonical_runner = tmp_path / "src" / "phrase_automation_tmux_runner.sh"
    env["FAKE_TMUX_PANE_COMMAND"] = f"bash {canonical_runner}"
    command_log = tmp_path / "tmux_commands"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    commands = command_log.read_text(encoding="utf-8")
    assert f"respawn-window -k -c {active_worktree}" not in commands
    assert (
        f"PHRASE_AUTOMATION_PROJECT_DIR={active_worktree} exec bash "
        f"{active_worktree}/src/phrase_automation_tmux_runner.sh"
    ) not in commands
    log_text = (tmp_path / ".log" / "phrase_automation_supervisor.log").read_text(
        encoding="utf-8"
    )
    assert "Correcting stale tmux project directory" not in log_text


def test_supervisor_replaces_worktree_interceptor_with_canonical_runner(tmp_path):
    """A worktree-bound app pane must return to the service checkout."""
    _write_fake_tmux(tmp_path)
    active_worktree = tmp_path / "feature-worktree"
    (active_worktree / "src").mkdir(parents=True)
    env = _supervisor_env(tmp_path)
    env["FAKE_TMUX_ACTIVE_WORKTREE"] = str(active_worktree)
    env["FAKE_TMUX_APP_EXISTS"] = "1"
    env["FAKE_TMUX_PANE_COMMAND"] = (
        f"bash {active_worktree}/src/phrase_automation_tmux_runner.sh"
    )
    command_log = tmp_path / "tmux_commands"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    commands = command_log.read_text(encoding="utf-8")
    assert (
        f"respawn-window -k -c {tmp_path} -t phrase_automation_test:app"
    ) in commands
    assert str(tmp_path / "src" / "phrase_automation_tmux_runner.sh") in commands
    assert f"respawn-window -k -c {active_worktree}" not in commands


def test_supervisor_replaces_stale_app_command_with_canonical_runner(tmp_path):
    """A correct session env must not preserve a worktree-bound respawn command."""
    _write_fake_tmux(tmp_path)
    env = _supervisor_env(tmp_path)
    env["FAKE_TMUX_APP_EXISTS"] = "1"
    env["FAKE_TMUX_PANE_COMMAND"] = "bash /stale/worktree/runner.sh"
    command_log = tmp_path / "tmux_commands"

    proc = subprocess.Popen(
        ["bash", str(SUPERVISOR)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        time.sleep(1.5)
        assert proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=5)

    commands = command_log.read_text(encoding="utf-8")
    assert (
        f"respawn-window -k -c {tmp_path} -t phrase_automation_test:app"
    ) in commands
    assert str(tmp_path / "src" / "phrase_automation_tmux_runner.sh") in commands


def test_supervisor_scripts_are_executable():
    """Installer expects the shipped tmux scripts to stay executable."""
    assert SUPERVISOR.is_file() and os.access(SUPERVISOR, os.X_OK)
    assert RUNNER.is_file() and os.access(RUNNER, os.X_OK)
