#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${PHRASE_AUTOMATION_PROJECT_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
TMUX_SESSION="${PHRASE_AUTOMATION_TMUX_SESSION:-phrase_automation}"
APP_WINDOW="${PHRASE_AUTOMATION_TMUX_APP_WINDOW:-app}"
SHELL_WINDOW="${PHRASE_AUTOMATION_TMUX_SHELL_WINDOW:-shell}"
CHECK_INTERVAL_SECONDS="${PHRASE_AUTOMATION_TMUX_CHECK_SECONDS:-5}"
ACTIVE_WORKTREE_ENV="PHRASE_AUTOMATION_ACTIVE_WORKTREE"
LOG_DIR="${PROJECT_DIR}/.log"
LOG_FILE="${LOG_DIR}/phrase_automation_supervisor.log"
STOP_REQUESTED=0
export PATH="${HOME}/.local/bin:${HOME}/.cargo/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
source "${SCRIPT_DIR}/logging.sh"

# Record that systemd asked the supervisor to stop.
request_stop() {
  STOP_REQUESTED=1
  pa_log "Stop requested for tmux supervisor."
}

# Run a tmux command, log recoverable failures, and never abort the supervisor.
run_tmux() {
  local description="$1"
  shift

  if "$@"; then
    return 0
  fi

  local status="$?"
  pa_log "${description} failed (exit ${status}); will retry on next check."
  return 1
}

# Return success when the managed tmux session already exists.
session_exists() {
  tmux has-session -t "$TMUX_SESSION" >/dev/null 2>&1
}

# Return success when a named window exists inside the managed session.
window_exists() {
  local window_name="$1"
  tmux list-windows -t "$TMUX_SESSION" -F "#{window_name}" 2>/dev/null | grep -Fx "$window_name" >/dev/null
}

# Read one variable from the managed tmux session environment.
session_environment_value() {
  local variable="$1"
  tmux show-environment -t "$TMUX_SESSION" "$variable" 2>/dev/null || true
}

# Return the explicitly selected worktree, if the agent has activated one.
session_active_worktree() {
  local value
  value="$(session_environment_value "$ACTIVE_WORKTREE_ENV")"
  case "$value" in
    ${ACTIVE_WORKTREE_ENV}=*)
      printf '%s\n' "${value#${ACTIVE_WORKTREE_ENV}=}"
      ;;
  esac
}

# Print the project directory used by the interceptor process.
#
# PHRASE_AUTOMATION_ACTIVE_WORKTREE is only the launch directory for agent
# terminals (see env_reference). Pointing the interceptor at a worktree
# respawns main.py, destroys/recreates uinput, and starts mutter's NVIDIA
# RandR hardware-probe loop.
session_project_dir() {
  local value

  value="$(session_environment_value PHRASE_AUTOMATION_PROJECT_DIR)"
  case "$value" in
    PHRASE_AUTOMATION_PROJECT_DIR=*)
      printf '%s\n' "${value#PHRASE_AUTOMATION_PROJECT_DIR=}"
      ;;
    *)
      printf '%s\n' "$PROJECT_DIR"
      ;;
  esac
}

# Return the runner path belonging to one project checkout.
runner_path_for_project() {
  printf '%s\n' "$1/src/phrase_automation_tmux_runner.sh"
}

# Print the runner command with the active project directory and its runner.
runner_command() {
  local runtime_dir
  runtime_dir="$(session_project_dir)"
  printf 'PHRASE_AUTOMATION_PROJECT_DIR=%q exec bash %q' \
    "$runtime_dir" "$(runner_path_for_project "$runtime_dir")"
}

# Return success when the app pane will respawn from the active runner.
app_window_uses_expected_runner() {
  local command
  local expected_runner
  expected_runner="$(runner_path_for_project "$(session_project_dir)")"
  command="$(
    tmux display-message -p -t "${TMUX_SESSION}:${APP_WINDOW}" \
      '#{pane_start_command}' 2>/dev/null || true
  )"
  case "$command" in
    *"$expected_runner"*) return 0 ;;
    *) return 1 ;;
  esac
}

# Launch the dedicated app pane through the shared preservation owner.
# Parameters: none. Returns: shared recorder launch status.
start_recorded_app() {
  printf 'parameters=none\n'
  local runtime_dir
  local status=0
  runtime_dir="$(session_project_dir)"
  "${HOME}/.local/bin/tmux-background-output" start \
    --target "${TMUX_SESSION}:${APP_WINDOW}" \
    --archive-dir "${runtime_dir}/.log/scrollback/app" --cwd "$runtime_dir" \
    -- bash -c "$(runner_command)" || status="$?"
  printf '%s\n' "$status"
  return "$status"
}

# Re-execute only the app pane, preserving its previous background output.
# Parameters: none. Returns: None.
respawn_app_window() {
  printf 'parameters=none\n'
  pa_log "Respawning app window '${APP_WINDOW}' with preserved scrollback."
  start_recorded_app || pa_log "App preservation/reload failed; will retry."
  printf '0\n'
}

# Keep the interceptor pinned to the service checkout. Worktree overrides stay
# in the tmux environment for launched prompts and must not move main.py.
sync_session_project_dir() {
  local active_worktree
  local current

  active_worktree="$(session_active_worktree)"
  if [ -n "$active_worktree" ] && [ ! -d "$active_worktree" ]; then
    pa_log "Active tmux worktree '${active_worktree}' is missing; clearing override."
    if ! run_tmux "tmux active worktree override removal" \
      tmux set-environment -t "$TMUX_SESSION" -u "$ACTIVE_WORKTREE_ENV"; then
      return 0
    fi
  fi

  current="$(session_project_dir)"
  if [ "$current" = "$PROJECT_DIR" ]; then
    return 0
  fi

  pa_log "Correcting stale tmux project directory '${current:-unset}' to '${PROJECT_DIR}'."
  if ! run_tmux "tmux project environment update" \
    tmux set-environment -t "$TMUX_SESSION" \
      PHRASE_AUTOMATION_PROJECT_DIR "$PROJECT_DIR"; then
    return 0
  fi
  if window_exists "$APP_WINDOW"; then
    respawn_app_window
  fi
}

# Start the app window inside the managed tmux session.
# Parameters: none. Returns: None.
start_app_window() {
  printf 'parameters=none\n'
  pa_log "Starting app window '${APP_WINDOW}' in tmux session '${TMUX_SESSION}'."
  if run_tmux "tmux new-window for '${APP_WINDOW}'" \
    tmux new-window -d -t "$TMUX_SESSION" -n "$APP_WINDOW" -c "$(session_project_dir)" \
      "sleep infinity"; then
    start_recorded_app || pa_log "App preservation/start failed; will retry."
  fi
  printf '0\n'
}

# Start a maintenance shell inside the managed tmux session.
start_shell_window() {
  pa_log "Starting shell window '${SHELL_WINDOW}' in tmux session '${TMUX_SESSION}'."
  run_tmux "tmux new-window for '${SHELL_WINDOW}'" \
    tmux new-window -d -t "$TMUX_SESSION" -n "$SHELL_WINDOW" -c "$PROJECT_DIR" \
    || true
}

# Start the managed tmux session in the project directory.
start_session() {
  pa_log "Creating tmux session '${TMUX_SESSION}' in ${PROJECT_DIR}."
  if ! run_tmux "tmux new-session for '${TMUX_SESSION}'" \
    tmux new-session -d -s "$TMUX_SESSION" -n "$SHELL_WINDOW" -c "$PROJECT_DIR"; then
    return 0
  fi
  # tmux only imports variables from update-environment's allowlist when it
  # creates a session. Seed our project path explicitly before building the app
  # command, otherwise a cold login starts once from an empty path and retries
  # five seconds later from the canonical checkout.
  if ! run_tmux "tmux initial project environment update" \
    tmux set-environment -t "$TMUX_SESSION" \
      PHRASE_AUTOMATION_PROJECT_DIR "$PROJECT_DIR"; then
    return 0
  fi
  start_app_window
  tmux select-window -t "${TMUX_SESSION}:${APP_WINDOW}" >/dev/null 2>&1 || true
}

# Ensure the managed tmux session and expected windows are present.
ensure_session() {
  if ! session_exists; then
    start_session
    return 0
  fi

  sync_session_project_dir

  if ! window_exists "$APP_WINDOW"; then
    start_app_window
  elif ! app_window_uses_expected_runner; then
    pa_log "Replacing stale app-window command with active runner."
    respawn_app_window
  fi

  if ! window_exists "$SHELL_WINDOW"; then
    start_shell_window
  fi
}

# Stop the managed tmux session when the user service stops or restarts.
stop_session() {
  pa_log "Stopping tmux session '${TMUX_SESSION}'."
  tmux kill-session -t "$TMUX_SESSION" >/dev/null 2>&1 || true
}

# Keep the tmux session alive until systemd stops this supervisor.
supervise_session() {
  trap request_stop INT TERM
  pa_log "Supervising tmux session '${TMUX_SESSION}' with ${CHECK_INTERVAL_SECONDS}s checks."

  while [ "$STOP_REQUESTED" -eq 0 ]; do
    ensure_session || pa_log "ensure_session reported recoverable tmux errors; supervisor continues."
    sleep "$CHECK_INTERVAL_SECONDS" &
    wait "$!" || true
  done

  stop_session
}

supervise_session
