#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="${KBW_PROJECT_DIR:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
LOG_DIR="${PROJECT_DIR}/.log"
LOG_FILE="${LOG_DIR}/install_tmux_autostart.log"
source "${SCRIPT_DIR}/logging.sh"
SERVICE_NAME="phrase-automation-tmux.service"
SERVICE_DIR="${HOME}/.config/systemd/user"
SERVICE_PATH="${SERVICE_DIR}/${SERVICE_NAME}"
TMUX_SESSION="${KBW_TMUX_SESSION:-phrase_automation}"

# Print the primary checkout that owns the shared Git directory. Linked
# worktrees are intentionally temporary runtime selections; persisting one in
# a user service would make the next boot run stale code or fail after cleanup.
# Args: none. Output: absolute persistent checkout path.
resolve_service_project_dir() {
  local common_git_dir
  local primary_checkout

  if common_git_dir="$(
    git -C "$PROJECT_DIR" rev-parse --path-format=absolute --git-common-dir 2>/dev/null
  )"; then
    primary_checkout="$(dirname "$common_git_dir")"
    if [ -f "${primary_checkout}/src/phrase_automation_tmux_supervisor.sh" ]; then
      printf '%s\n' "$primary_checkout"
      return 0
    fi
  fi

  printf '%s\n' "$PROJECT_DIR"
}

SERVICE_PROJECT_DIR="$(resolve_service_project_dir)"

# notice_existing_env_var VAR [EXTRA_FILE...] — Print a clear notice when VAR
# already exists in the user's system before the installer writes it into the
# env file or the systemd unit. Checks the current environment, the user's
# shell rc files, /etc/environment, the systemd user environment, and any
# extra files (existing env file / unit) passed as arguments. Best-effort:
# never fails the install.
# Args: $1 — variable name; $@ — extra files to grep for "VAR=" lines.
notice_existing_env_var() {
  local var="$1"; shift
  local rc extra value
  if [[ -n "${!var:-}" ]]; then
    pa_log "Notice: $var already exists in the current environment (${!var}) - the installer will overwrite it"
  fi
  for rc in "$HOME/.bashrc" "$HOME/.profile" "$HOME/.zshrc" /etc/environment; do
    if [ -f "$rc" ] && grep -qE "^[[:space:]]*(export[[:space:]]+)?$var=" "$rc" 2>/dev/null; then
      value="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$var=" "$rc" 2>/dev/null | tail -1 | sed -E "s/^[[:space:]]*(export[[:space:]]+)?$var=//")"
      pa_log "Notice: $var already exists in $rc ($value) - the installer will overwrite it"
    fi
  done
  if command -v systemctl >/dev/null 2>&1; then
    value="$(systemctl --user show-environment 2>/dev/null | grep -E "^$var=" | tail -1 | sed -E "s/^$var=//" || true)"
    if [ -n "$value" ]; then
      pa_log "Notice: $var already exists in the systemd user environment ($value) - the installer will overwrite it"
    fi
  fi
  for extra in "$@"; do
    if [ -f "$extra" ] && grep -qE "(^|[[:space:]])(Environment=)?$var=" "$extra" 2>/dev/null; then
      value="$(grep -E "(^|[[:space:]])(Environment=)?$var=" "$extra" 2>/dev/null | tail -1 | sed -E "s/^(Environment=)?$var=//")"
      pa_log "Notice: $var already exists in $extra ($value) - the installer will overwrite it"
    fi
  done
}

# Persist the review-monitor choice in the user-editable env file that the
# service loads through its EnvironmentFile line, so it survives reboots and
# can be changed after installation with a plain edit plus a service restart.
# Parameters: none. Returns: 0 (invalid or empty values are skipped with a log).
write_review_monitor_env() {
  printf 'parameters=none\n'
  local value="${KBW_REVIEW_MONITOR:-}"
  case "$value" in
    primary|vertical) ;;
    "")
      printf '0\n'
      return 0
      ;;
    *)
      pa_log "Ignoring invalid KBW_REVIEW_MONITOR='$value' (expected primary or vertical)."
      printf '0\n'
      return 0
      ;;
  esac
  local env_dir="$HOME/.config/phrase-automation"
  local env_file="$env_dir/env"
  notice_existing_env_var KBW_REVIEW_MONITOR "$env_file"
  mkdir -p "$env_dir"
  touch "$env_file"
  local tmp_file="$env_file.tmp"
  awk -F= -v key="KBW_REVIEW_MONITOR" '$1 != key' "$env_file" >"$tmp_file"
  printf '%s=%s\n' "KBW_REVIEW_MONITOR" "$value" >>"$tmp_file"
  mv "$tmp_file" "$env_file"
  pa_log "Saved KBW_REVIEW_MONITOR=$value to $env_file"
  printf '0\n'
}

# Write the user systemd unit that supervises the tmux session.
write_service_file() {
  # Notify before writing the unit environment: these variables may already
  # exist in the current environment, shell rc files, /etc/environment, the
  # systemd user environment, the env file, or a previous unit.
  notice_existing_env_var KBW_PROJECT_DIR "$SERVICE_PATH" "$HOME/.config/phrase-automation/env"
  notice_existing_env_var KBW_TMUX_SESSION "$SERVICE_PATH" "$HOME/.config/phrase-automation/env"
  mkdir -p "$SERVICE_DIR"
  cat >"$SERVICE_PATH" <<EOF
[Unit]
Description=Linux Keyboard Workflows tmux session
After=graphical-session.target
Wants=graphical-session.target

[Service]
Type=simple
Environment=KBW_PROJECT_DIR=${SERVICE_PROJECT_DIR}
Environment=KBW_TMUX_SESSION=${TMUX_SESSION}
EnvironmentFile=-%h/.config/phrase-automation/env
ExecStart=/usr/bin/env bash ${SERVICE_PROJECT_DIR}/src/phrase_automation_tmux_supervisor.sh
ExecStop=-/usr/bin/tmux kill-session -t ${TMUX_SESSION}
Restart=always
RestartSec=3

[Install]
WantedBy=default.target
EOF
}

# Make runtime scripts executable after cloning or checkout updates.
make_runtime_scripts_executable() {
  chmod +x \
    "${SERVICE_PROJECT_DIR}/src/phrase_automation_tmux_runner.sh" \
    "${SERVICE_PROJECT_DIR}/src/phrase_automation_tmux_supervisor.sh"
}

# Install the framework-owned background recorder for standalone startup.
# Parameters: none. Returns: zero on success; nonzero if the framework is missing.
install_background_recorder() {
  printf 'parameters=none\n'
  local directory
  local status=1
  for directory in "${ISC_COMPONENT_LIB_DIR:-}" "${ISC_FUNCTIONS_DIR:-}" \
    "$SERVICE_PROJECT_DIR/.installer-support" \
    "$SERVICE_PROJECT_DIR/../linux_installation_scripts_functions" \
    "$HOME/projects/linux_installation_scripts_functions" \
    "${XDG_CACHE_HOME:-$HOME/.cache}/installation_scripts/components"; do
    if [ -f "$directory/tmux_background_output.py" ]; then
      status=0
      install -D -m 0755 "$directory/tmux_background_output.py" \
        "$HOME/.local/bin/tmux-background-output" || status="$?"
      printf '%s\n' "$status"
      return "$status"
    fi
  done
  printf 'Shared tmux output recorder is missing; install linux_installation_scripts_functions first.\n' >&2
  printf '1\n'
  return 1
}

# Enable the service for the logged-in user and start it now.
enable_user_service() {
  systemctl --user daemon-reload
  systemctl --user enable --now "$SERVICE_NAME"
}

# Warn when the app cannot create virtual keyboard events as the current user.
warn_if_uinput_is_unavailable() {
  if [ -e /dev/uinput ] && [ ! -w /dev/uinput ]; then
    echo "WARNING: ${USER} cannot write /dev/uinput yet."
    echo "Run: sudo ${SERVICE_PROJECT_DIR}/src/configure_input_permissions.sh ${USER}"
    echo "Then restart with: systemctl --user restart ${SERVICE_NAME}"
  fi
}

# Best-effort linger enables the user service to survive without a desktop login.
enable_linger_if_available() {
  if command -v loginctl >/dev/null 2>&1; then
    loginctl enable-linger "$USER" >/dev/null 2>&1 || true
  fi
}

# Install the tmux-backed autostart service.
# Parameters: none. Returns: installation status.
install_autostart() {
  printf 'parameters=none\n'
  install_background_recorder || { printf '1\n'; return 1; }
  if [ "$SERVICE_PROJECT_DIR" != "$PROJECT_DIR" ]; then
    pa_log "Installing reboot service from primary checkout ${SERVICE_PROJECT_DIR}; source worktree ${PROJECT_DIR} remains a transient runtime selection."
  else
    pa_log "Installing reboot service from primary checkout ${SERVICE_PROJECT_DIR}."
  fi
  make_runtime_scripts_executable
  write_review_monitor_env
  write_service_file
  enable_user_service
  enable_linger_if_available
  warn_if_uinput_is_unavailable
  systemctl --user status "$SERVICE_NAME" --no-pager || true
  printf '0\n'
}

install_autostart
