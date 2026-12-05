#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${PHRASE_AUTOMATION_PROJECT_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
RESTART_DELAY_SECONDS="${PHRASE_AUTOMATION_RESTART_SECONDS:-15}"
INPUT_SETTLE_SECONDS="${PHRASE_AUTOMATION_INPUT_SETTLE_SECONDS:-10}"
LOG_DIR="${PROJECT_DIR}/.log"
LOG_FILE="${LOG_DIR}/phrase_automation_runner.log"
export PATH="${HOME}/.local/bin:${HOME}/.cargo/bin:/usr/local/bin:/usr/bin:/bin:${PATH:-}"
# The § sequence overlay spawns a GTK helper that needs an X display. Default to
# :0 when the service environment does not already provide one; the overlay is
# enabled by default and can be turned off with
# PHRASE_AUTOMATION_DISABLE_OVERLAY=1 (the interceptor itself is unaffected).
export DISPLAY="${DISPLAY:-:0}"
# Overlay protocol tracing is extremely high volume and therefore opt-in. A
# caller enables it with PHRASE_AUTOMATION_OVERLAY_DEBUG=1; the app receives a
# private, bounded file path rather than the flag value.
if [ "${PHRASE_AUTOMATION_OVERLAY_DEBUG:-}" = "1" ]; then
  OVERLAY_DEBUG_PATH="${LOG_DIR}/overlay_debug.log"
  export PHRASE_AUTOMATION_OVERLAY_DEBUG="$OVERLAY_DEBUG_PATH"
else
  unset PHRASE_AUTOMATION_OVERLAY_DEBUG
fi
source "${SCRIPT_DIR}/logging.sh"

# Export the current Mutter XWayland cookie for login-started processes.
# systemd/tmux reliably preserve DISPLAY and XDG_RUNTIME_DIR, but Mutter creates
# XAUTHORITY dynamically after login and does not always publish it to the user
# manager. Recovering it before Python starts lets xrandr size the notes menu and
# lets every GTK helper connect to XWayland after a reboot.
configure_x11_session_environment() {
  local runtime_dir
  local user_id
  local newest_authority

  if [ -z "${DISPLAY:-}" ]; then
    pa_log "No X display is configured; leaving XAUTHORITY unset."
    return 0
  fi

  if [ -n "${XAUTHORITY:-}" ] && [ -r "$XAUTHORITY" ]; then
    pa_log "Using the inherited readable XAUTHORITY file."
    return 0
  fi

  user_id="$(id -u)"
  runtime_dir="${XDG_RUNTIME_DIR:-/run/user/${user_id}}"
  newest_authority="$({
    find "$runtime_dir" -maxdepth 1 -type f -uid "$user_id" \
      -name '.mutter-Xwaylandauth.*' -printf '%T@ %p\n' 2>/dev/null || true
  } | sort -nr | head -n 1 | cut -d' ' -f2-)"

  if [ -n "$newest_authority" ] && [ -r "$newest_authority" ]; then
    export XAUTHORITY="$newest_authority"
    pa_log "Recovered Mutter XAUTHORITY for the reboot-started app."
    return 0
  fi

  unset XAUTHORITY
  pa_log "Mutter XAUTHORITY is not available yet; X11 probes may use fallback sizing."
}

# Return the checked-out branch name so pulls follow the active branch.
current_branch() {
  git -C "$PROJECT_DIR" branch --show-current
}

# Return the configured origin URL for network readiness checks.
origin_remote_url() {
  git -C "$PROJECT_DIR" remote get-url origin 2>/dev/null || true
}

# Extract the hostname from common HTTPS and SSH git remote URL formats.
remote_host_from_url() {
  local remote_url="$1"
  local without_protocol
  local without_user

  case "$remote_url" in
    http://*|https://*)
      without_protocol="${remote_url#*://}"
      echo "${without_protocol%%/*}"
      ;;
    ssh://*)
      without_protocol="${remote_url#ssh://}"
      without_user="${without_protocol#*@}"
      echo "${without_user%%[:/]*}"
      ;;
    *@*:*)
      without_user="${remote_url#*@}"
      echo "${without_user%%:*}"
      ;;
  esac
}

# Return success when the git remote host can be resolved right now.
remote_host_is_resolvable() {
  local remote_url
  local remote_host

  remote_url="$(origin_remote_url)"
  if [ -z "$remote_url" ]; then
    return 1
  fi

  remote_host="$(remote_host_from_url "$remote_url")"
  if [ -z "$remote_host" ]; then
    return 0
  fi

  getent hosts "$remote_host" >/dev/null 2>&1
}

# Run a git update command and report failures without blocking startup.
run_update_command() {
  local description="$1"
  shift

  if "$@"; then
    pa_log "${description} completed."
    return 0
  fi

  pa_log "${description} failed; continuing with the checkout already on disk."
  return 1
}

# Return success when local edits are present and should be protected.
has_local_changes() {
  ! git -C "$PROJECT_DIR" diff --quiet || ! git -C "$PROJECT_DIR" diff --cached --quiet
}

# Update the checkout when it is clean, preserving any active local edits.
update_checkout() {
  if ! git -C "$PROJECT_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    pa_log "Phrase automation project is not a git checkout; skipping update."
    return
  fi

  if has_local_changes; then
    pa_log "Local changes detected; skipping git pull so edits are not overwritten."
    return
  fi

  local branch
  branch="$(current_branch)"
  if [ -z "$branch" ]; then
    pa_log "Detached HEAD checkout; skipping git pull."
    return
  fi

  if ! remote_host_is_resolvable; then
    pa_log "Git remote host is not resolvable yet; skipping update for this startup."
    return
  fi

  run_update_command "Git fetch" git -C "$PROJECT_DIR" fetch --prune origin || return 0
  run_update_command "Git pull" git -C "$PROJECT_DIR" pull --ff-only origin "$branch" || return 0
}

# Return success when the current user can create virtual keyboard events.
uinput_is_available() {
  [ -e /dev/uinput ] && [ -w /dev/uinput ]
}

# Print the root command needed to repair uinput access.
print_uinput_help() {
  pa_log "/dev/uinput is not writable by ${USER}; phrase_automation cannot emit keys yet."
  pa_log "Run: sudo ${PROJECT_DIR}/src/configure_input_permissions.sh ${USER}"
  pa_log "Then restart: systemctl --user restart phrase-automation-tmux.service"
}

# Give udev and late USB/Bluetooth receivers time to expose input devices after boot.
wait_for_input_devices_to_settle() {
  if command -v udevadm >/dev/null 2>&1; then
    udevadm settle --timeout="$INPUT_SETTLE_SECONDS" || true
  fi

  if [ "$INPUT_SETTLE_SECONDS" -gt 0 ]; then
    pa_log "Waiting ${INPUT_SETTLE_SECONDS}s for input devices to settle."
    sleep "$INPUT_SETTLE_SECONDS"
  fi
}

# Synchronize dependencies and run the interceptor once.
run_app_once() {
  cd "$PROJECT_DIR"
  pa_log "Starting one phrase_automation app run from ${PROJECT_DIR}."

  if ! uinput_is_available; then
    print_uinput_help
    return 1
  fi

  update_checkout
  uv sync
  wait_for_input_devices_to_settle
  configure_x11_session_environment
  uv run python main.py
}

# Keep the app process running in this tmux window and preserve failure output.
run_app_forever() {
  while true; do
    set +e
    run_app_once
    local status="$?"
    set -e

    pa_log "phrase_automation exited with status ${status}; restarting in ${RESTART_DELAY_SECONDS}s."
    sleep "$RESTART_DELAY_SECONDS"
  done
}

run_app_forever
