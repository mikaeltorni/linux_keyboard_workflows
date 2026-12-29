#!/usr/bin/env bash
# install.sh — Linux Keyboard Workflows Installer (Entry Point)
#
# This is the entry point for the linux_keyboard_workflows repository.
# It handles:
#   1. Root-level setup: udev rules, group configuration for input devices
#   2. User-level setup: Python package installation via uv, tmux service autostart
#
# Usage: bash install.sh        # user-level setup; root-only steps skipped and reported
#        sudo bash install.sh   # full setup including udev rules and apt packages

set -euo pipefail

TARGET_USER="${SUDO_USER:-$USER}"
TARGET_UID="$(id -u "$TARGET_USER")"
TARGET_HOME="$(getent passwd "$TARGET_USER" | cut -d: -f6)"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$SCRIPT_DIR"

msg() { printf "\n==> %s\n" "$*"; }

run_as_target() {
  if [ "$(id -un)" = "$TARGET_USER" ]; then
    env \
      HOME="$TARGET_HOME" \
      USER="$TARGET_USER" \
      LOGNAME="$TARGET_USER" \
      XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
      DISPLAY="${DISPLAY:-:0}" \
      KBW_PROJECT_DIR="$PROJECT_DIR" \
      "$@"
  else
    sudo -H -u "$TARGET_USER" env \
      HOME="$TARGET_HOME" \
      USER="$TARGET_USER" \
      LOGNAME="$TARGET_USER" \
      XDG_RUNTIME_DIR="/run/user/${TARGET_UID}" \
      DISPLAY="${DISPLAY:-:0}" \
      KBW_PROJECT_DIR="$PROJECT_DIR" \
      "$@"
  fi
}

is_root() { [ "$(id -u)" -eq 0 ]; }

# Root-only steps skipped during a non-root run; reported at the end.
SUDO_REQUIRED_STEPS=()
note_sudo_required() { SUDO_REQUIRED_STEPS+=("$1"); msg "SKIP (requires sudo): $1"; }
report_sudo_required() {
  [ "${#SUDO_REQUIRED_STEPS[@]}" -eq 0 ] && return 0
  msg "The following steps still require root and were skipped:"
  printf '    - %s\n' "${SUDO_REQUIRED_STEPS[@]}"
  msg "Apply them with: sudo bash install.sh"
}

###############################################################################
# Optional-feature flag file
###############################################################################
# Each optional feature component records its id in a plain-text file the
# running service reads (see src/feature_flags.py). Immediately before optional
# components run, the installer rebuilds the file from the install receipts so
# it always mirrors the components that are actually installed. A partial run
# (e.g. the master installer selecting a single component while everything else
# is "leave as-is") must never wipe the flags of components that stay installed.
# The core (interceptor, pa command, tmux service) never consults this file and
# keeps working regardless of selection.
PA_FEATURE_FLAGS_DIR="$TARGET_HOME/.config/phrase-automation"
PA_FEATURE_FLAGS_FILE="$PA_FEATURE_FLAGS_DIR/enabled_features"
PA_KEY_LOGGING_CONFIG="$PA_FEATURE_FLAGS_DIR/key-logging.conf"
PA_NOTES_GIT_CONFIG="$PA_FEATURE_FLAGS_DIR/notes-git.conf"
PA_DEADLINE_CONFIG="$PA_FEATURE_FLAGS_DIR/deadline-notifications.json"
KBW_KEY_LOGGING_EXPLICIT_SELECTION=0
# The private notes checkout lives next to this repository checkout so the two
# directories sit side by side under the same projects root.
PA_NOTES_GIT_DIR="$(cd "$PROJECT_DIR/.." && pwd)/phrase_automation_notes"

# Feature ids that use the enabled-features flag file (kept in sync with
# src/feature_flags.py KNOWN_FEATURES; the git_notes family uses notes-git.conf
# instead of a flag).
PA_FLAG_FEATURES=(sequence_overlay sound_effects kitty_overlays notes_overlay deadline_notifications name_transformer api_commands devbuild)

# Rebuild the enabled-features file from install receipts so this run starts
# from the set of features that are still installed; selected components then
# (re-)append their ids via record_feature. Never blank-truncates, so an
# unselected-but-installed component keeps working after a partial re-run.
sync_feature_flags() {
  local receipt_dir id lines=""
  receipt_dir="$(_isc_receipt_dir)"
  for id in "${PA_FLAG_FEATURES[@]}"; do
    [ -f "$receipt_dir/$id" ] && lines+="$id"$'\n'
  done
  # No receipts (e.g. a setup that predates receipt tracking) must not truncate
  # an *existing* selection to an empty file: an empty file disables every
  # feature, whereas a missing file means all-enabled.
  #
  # A genuinely fresh machine has neither receipts nor a flags file, and there
  # the missing-file default is wrong: it advertises every optional feature as
  # enabled even when the user installed none of them, so the runtime invokes
  # helpers that were never set up. Write the file in that case so the blank
  # install starts from "nothing enabled" and record_feature adds back exactly
  # what this run installs.
  if [ -z "$lines" ] && run_as_target test -e "$PA_FEATURE_FLAGS_FILE"; then
    return 0
  fi
  run_as_target bash -c '
    dir="$1"; file="$2"; content="$3"
    mkdir -p "$dir"
    printf "%s" "$content" > "$file"
  ' _ "$PA_FEATURE_FLAGS_DIR" "$PA_FEATURE_FLAGS_FILE" "$lines"
}

# Append a feature id to the enabled-features file (idempotently).
record_feature() {
  local id="$1"
  run_as_target bash -c '
    dir="$1"; file="$2"; id="$3"
    mkdir -p "$dir"
    touch "$file"
    grep -qxF "$id" "$file" || printf "%s\n" "$id" >> "$file"
  ' _ "$PA_FEATURE_FLAGS_DIR" "$PA_FEATURE_FLAGS_FILE" "$id"
}

# Remove a feature id from the enabled-features file (idempotently). The running
# service re-reads the file, so dropping the flag deactivates the feature. The
# shared apt dependencies are intentionally left installed (they may be used by
# other features or the user directly).
forget_feature() {
  local id="$1"
  run_as_target bash -c '
    file="$1"; id="$2"
    [ -f "$file" ] || exit 0
    grep -vxF "$id" "$file" > "$file.tmp" 2>/dev/null || true
    mv "$file.tmp" "$file" 2>/dev/null || true
  ' _ "$PA_FEATURE_FLAGS_FILE" "$id"
}

# detect_pa_feature ID - true when ID is recorded in the enabled-features file.
detect_pa_feature() {
  run_as_target grep -qxF "$1" "$PA_FEATURE_FLAGS_FILE" 2>/dev/null
}

detect_sequence_overlay() {
  detect_pa_feature sequence_overlay && dpkg -l python3-gi >/dev/null 2>&1
}
detect_sound_effects()    { detect_pa_feature sound_effects && command -v ffplay >/dev/null 2>&1; }
detect_kitty_overlays()   { detect_pa_feature kitty_overlays && dpkg -l kitty >/dev/null 2>&1; }
detect_notes_overlay()    { detect_pa_feature notes_overlay && dpkg -l python3-gi >/dev/null 2>&1; }
detect_devbuild()         { detect_pa_feature devbuild && dpkg -l python3-gi >/dev/null 2>&1; }
detect_deadline_notifications() { detect_pa_feature deadline_notifications && [ -f "$PA_DEADLINE_CONFIG" ]; }
detect_git_notes()        { grep -qxF 'mode=git' "$PA_NOTES_GIT_CONFIG" 2>/dev/null; }
detect_notes_auto_commit(){ grep -qxF 'auto_commit=true' "$PA_NOTES_GIT_CONFIG" 2>/dev/null; }
detect_notes_auto_push()  { grep -qxF 'auto_push=true' "$PA_NOTES_GIT_CONFIG" 2>/dev/null; }
detect_notes_auto_pull()  { grep -qxF 'auto_pull=true' "$PA_NOTES_GIT_CONFIG" 2>/dev/null; }
detect_name_transformer() {
  detect_pa_feature name_transformer && (command -v wl-clipboard >/dev/null 2>&1 || command -v xclip >/dev/null 2>&1)
}
detect_api_commands() {
  # Feature is live when its flag is recorded; the OpenRouter key is checked at
  # runtime (the feature degrades to an error toast when OPENROUTER_API_KEY is
  # missing), so presence of the key is not required for detection here.
  detect_pa_feature api_commands
}
uninstall_sequence_overlay() { msg "Disabling sequence overlay";        forget_feature sequence_overlay; _isc_clear_receipt "sequence_overlay" || true; }
uninstall_sound_effects()    { msg "Disabling command sound effects";   forget_feature sound_effects; _isc_clear_receipt "sound_effects" || true; }
uninstall_kitty_overlays()   { msg "Disabling kitty command overlays";  forget_feature kitty_overlays; _isc_clear_receipt "kitty_overlays" || true; }
uninstall_notes_overlay()    { msg "Disabling § notes overlay";         forget_feature notes_overlay; _isc_clear_receipt "notes_overlay" || true; }
uninstall_devbuild()         { msg "Disabling §d development build status"; forget_feature devbuild; _isc_clear_receipt "devbuild" || true; }
uninstall_deadline_notifications() { msg "Disabling deadline notifications"; forget_feature deadline_notifications; _isc_clear_receipt "deadline_notifications" || true; }
uninstall_git_notes()        { msg "Switching notes storage to local fallback"; notes_config_set mode local; _isc_clear_receipt "git_notes" || true; restart_phrase_automation_service "notes storage"; }
uninstall_notes_auto_commit(){ notes_config_set auto_commit false; notes_config_set auto_push false; _isc_clear_receipt "notes_auto_commit" || true; restart_phrase_automation_service "notes auto-commit"; }
uninstall_notes_auto_push()  { notes_config_set auto_push false; _isc_clear_receipt "notes_auto_push" || true; restart_phrase_automation_service "notes auto-push"; }
uninstall_notes_auto_pull()  { notes_config_set auto_pull false; _isc_clear_receipt "notes_auto_pull" || true; restart_phrase_automation_service "notes auto-pull"; }
uninstall_name_transformer() { msg "Disabling clipboard name transformer"; forget_feature name_transformer; _isc_clear_receipt "name_transformer" || true; }
uninstall_api_commands() { msg "Disabling AI terminal-command generation (§ac)"; forget_feature api_commands; _isc_clear_receipt "api_commands" || true; }

key_logging_security_warning() {
  printf '\033[31m%s\033[0m\n' "KEY LOGGING SECURITY WARNING"
  printf '\033[31m%s\033[0m\n' "This feature records keys and typed sequence content for developer purposes only."
  printf '\033[31m%s\033[0m\n' "Logs are stored only on this machine, but may contain passwords or other sensitive text."
  printf '\033[31m%s\033[0m\n' "Remember to turn it off when debugging is complete for security."
}

# Persist the explicit key-logging choice with owner-only permissions.
set_key_logging_state() {
  local enabled="$1" config_dir
  config_dir="$(dirname "$PA_KEY_LOGGING_CONFIG")"
  run_as_target bash -c '
    dir="$1"; file="$2"; enabled="$3"
    umask 077
    mkdir -p "$dir"
    chmod 700 "$dir"
    printf "enabled=%s\n" "$enabled" > "$file.tmp"
    chmod 600 "$file.tmp"
    mv "$file.tmp" "$file"
  ' _ "$config_dir" "$PA_KEY_LOGGING_CONFIG" "$enabled"
}

# Reload the running process so a changed logging choice takes effect now.
# Restart the running user service so it reloads the setting named in $1
# (defaults to "key-logging" for the original callers). Never fails the
# caller: the setting is already saved and applies on the next start anyway.
restart_phrase_automation_service() {
  local setting="${1:-key-logging}"
  if ! run_as_target systemctl --user restart phrase-automation-tmux.service; then
    msg "WARN: ${setting} setting was saved, but the user service could not be restarted"
    return 0
  fi
  msg "Restarted phrase-automation-tmux.service with the new ${setting} setting"
}

configure_key_logging() {
  key_logging_security_warning
  if [ "${KBW_KEY_LOGGING_EXPLICIT_SELECTION:-0}" != "1" ] && \
     [ "${KBW_CONFIRM_KEY_LOGGING:-0}" != "1" ]; then
    if [[ -t 0 && -t 1 ]]; then
      local confirmation
      read -r -p "Type ENABLE KEY LOGGING to confirm: " confirmation
      if [ "$confirmation" != "ENABLE KEY LOGGING" ]; then
        msg "Key logging was not enabled"
        return 1
      fi
    else
      msg "ERROR: refusing to enable key logging without explicit confirmation"
      msg "Use --select key_logging, or set KBW_CONFIRM_KEY_LOGGING=1 for an audited unattended install"
      return 1
    fi
  fi
  set_key_logging_state true
  restart_phrase_automation_service
  msg "Developer key-event logging enabled"
}

detect_key_logging() {
  grep -qxF 'enabled=true' "$PA_KEY_LOGGING_CONFIG" 2>/dev/null
}

uninstall_key_logging() {
  msg "Disabling developer key-event logging"
  set_key_logging_state false
  restart_phrase_automation_service
  _isc_clear_receipt "key_logging" || true
}

###############################################################################
# Shared apt helper
###############################################################################
# Install the given apt packages, skipping ones already present, and recording a
# sudo-required note (instead of failing) when run without root. A missing
# package never aborts the installer: optional features degrade gracefully at
# runtime when their dependency is absent.
install_apt_packages() {
  local context="$1"; shift
  local packages=("$@")
  local missing=() pkg

  for pkg in "${packages[@]}"; do
    dpkg -s "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
  done

  if [ "${#missing[@]}" -eq 0 ]; then
    msg "$context: packages already installed"
    return 0
  fi
  if ! is_root; then
    note_sudo_required "apt install ${missing[*]} ($context)"
    return 0
  fi
  if command -v apt-get >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      "${missing[@]}" || {
        msg "WARN: $context package install failed — feature may degrade at runtime"
        return 0
      }
  else
    msg "WARN: apt-get not found — install ${missing[*]} manually for: $context"
  fi
}

# Provide the 7z executable required by the core pa fast-archive commands.
# Parameters: none. Returns: zero when present, warned, or handled by install_apt_packages; otherwise the helper status.
configure_archive_prerequisites() {
  printf 'parameters=none\n' >&2
  if run_as_target bash -c 'command -v 7z >/dev/null 2>&1'; then
    printf '0\n' >&2
    return 0
  fi
  if dpkg -s p7zip-full >/dev/null 2>&1; then
    msg "WARN: p7zip-full is installed, but 7z is not on PATH for user $TARGET_USER; fix the user's PATH or package installation"
    printf '0\n' >&2
    return 0
  fi
  local result=0
  install_apt_packages "pa fast-archive commands" p7zip-full || result=$?
  printf '%s\n' "$result" >&2
  return "$result"
}

# Install the GTK/X11 packages needed by any feature that renders an on-screen
# overlay. Kept as a helper so sequence, kitty, and notes modules each own their
# dependencies without duplicating the package list.
install_overlay_packages() {
  local context="$1"
  install_apt_packages "$context" \
    python3-gi \
    python3-gi-cairo \
    gir1.2-gtk-3.0 \
    x11-utils \
    x11-xserver-utils
}

###############################################################################
# Root-level setup: udev rules and group configuration
###############################################################################
configure_input_permissions() {
  msg "Configuring input device permissions (udev rules)..."

  if ! is_root; then
    # udev rules + group membership are kernel/system state — no user-level workaround.
    note_sudo_required "udev rules + input group setup: sudo bash $PROJECT_DIR/src/configure_input_permissions.sh $TARGET_USER"
    return 0
  fi

  if [ -f "$PROJECT_DIR/src/configure_input_permissions.sh" ]; then
    bash "$PROJECT_DIR/src/configure_input_permissions.sh" "$TARGET_USER" || {
      msg "WARN: udev rule configuration failed (continuing)"
    }
  else
    msg "WARN: configure_input_permissions.sh not found — skipping udev setup"
  fi
}

###############################################################################
# Optional feature: on-screen sequence overlay
###############################################################################
configure_sequence_overlay() {
  msg "Installing sequence overlay (GTK) dependencies..."

  # The overlay runs as a separate system-python process (PyGObject lives
  # system-wide, not inside the uv venv). These packages provide the GObject
  # introspection bindings plus the GTK 3 typelib it imports. The overlay is
  # centred on the primary monitor, so no AT-SPI caret tracking is needed;
  # xrandr/xprop place it on the primary X11 monitor.
  install_overlay_packages "sequence overlay"
  record_feature "sequence_overlay"
  _isc_mark_installed "sequence_overlay"
}

###############################################################################
# Optional feature: command sound effects
###############################################################################
configure_sound_effects() {
  msg "Installing sound effect playback dependency..."

  # ffmpeg ships ffplay, the first sound backend the player probes. Playback is
  # best-effort: a missing backend never disturbs interception (see
  # src/sound_player.py).
  install_apt_packages "sound effects" ffmpeg
  record_feature "sound_effects"
  _isc_mark_installed "sound_effects"
}

###############################################################################
# Optional feature: Kitty commands (§ki / §km / §ks / §gcl)
###############################################################################
# Install the Kitty command dependencies and enable the component.
# Parameters: none.
# Returns: status of marking the component installed.
configure_kitty_overlays() {
  msg "Installing Kitty command dependencies..."

  # The §ki/§km/§ks launchers open kitty terminals; without kitty the launcher
  # fails closed and the rest of the program is unaffected. They also use the
  # shared GTK overlay for free-form command entry, so this component installs
  # those overlay packages even when the standalone sequence overlay is off.
  install_overlay_packages "kitty command overlays"
  install_apt_packages "Kitty commands and clipboard clone" kitty git wl-clipboard xclip
  record_feature "kitty_overlays"
  _isc_mark_installed "kitty_overlays"
}

###############################################################################
# Optional feature: § notes overlay
###############################################################################
configure_notes_workspaces() {
  # linux_hotkey_setup owns the static GNOME workspace count (8). Notes may
  # still disable dynamic workspaces so xdotool destinations stay stable, but
  # this overlay must never write num-workspaces (it previously forced 10).
  msg "Leaving GNOME workspace count to linux_hotkey_setup (8 static workspaces)"
  if ! run_as_target gsettings set org.gnome.mutter dynamic-workspaces false; then
    msg "WARN: could not disable dynamic GNOME workspaces"
  fi
}

configure_notes_overlay() {
  msg "Enabling § notes overlay..."

  # Notes use the shared GTK overlay and the repository-root notes.json stash.
  # Recording the flag activates the §+arrow triggers in the running service.
  install_overlay_packages "notes overlay"
  install_apt_packages "notes taskbar jobs indicator" \
    gnome-shell-extension-appindicator
  configure_notes_workspaces
  install_apt_packages "notes workspace placement" xdotool
  # The card-image manager opens Zenity's native file chooser at the user's
  # screenshots directory. Clipboard paste still probes wl-paste/xclip at
  # runtime, but the picker must be available on a clean notes installation.
  install_apt_packages "notes card images" zenity wl-clipboard xclip
  # §+Right reviews exact agent worktrees and commits the accepted worktree.
  install_apt_packages "worktree code review" git
  # Ctrl+E opens the selected note in VS Code; install the CLI when possible.
  # shellcheck source=lib/vscode_install.sh
  source "$PROJECT_DIR/lib/vscode_install.sh"
  install_vscode_for_notes
  if ! command -v grok-build >/dev/null 2>&1 && ! command -v cursor >/dev/null 2>&1; then
    msg "WARN: neither grok-build nor cursor was found on PATH — code review remains available, but Enter/E editor handoff will fail until one is installed"
  fi
  if ! command -v kitty-terminal-description >/dev/null 2>&1; then
    msg "WARN: kitty-terminal-description not found — review acceptance and Goal refinement will fail closed until the shared OpenRouter/Qwen CLI is installed"
  fi
  record_feature "notes_overlay"
  _isc_mark_installed "notes_overlay"
}

###############################################################################
# Optional feature: §d loaded devbuild status overlay
###############################################################################
configure_devbuild() {
  msg "Enabling §d development build status overlay..."
  install_overlay_packages "devbuild status overlay"
  record_feature "devbuild"
  _isc_mark_installed "devbuild"
}

# Run the native settings helper, building it when missing or older than its source.
# Parameters: helper arguments. Returns: the helper's status, or nonzero when it cannot be built.
run_setup_tool() {
  printf 'arguments=%s\n' "$*" >&2
  local tool="$PROJECT_DIR/dist/kbw-setup" status=0
  # A program older than its source may lack the requested command.
  if [ ! -x "$tool" ] || [ -n "$(find "$PROJECT_DIR/rust/src" "$PROJECT_DIR/rust/review" "$PROJECT_DIR/rust/Cargo.lock" -type f -newer "$tool" -print -quit)" ]; then
    install_native_linker
    run_as_target bash "$PROJECT_DIR/scripts/build_rust_tools.sh" >/dev/null || return $?
  fi
  run_as_target "$tool" "$@" || status=$?
  printf '%s\n' "$status" >&2
  return "$status"
}

###############################################################################
# Optional feature: deadline notification overlay
###############################################################################
configure_deadline_notifications() {
  msg "Enabling deadline notification overlay..."
  install_overlay_packages "deadline notifications"
  install_apt_packages "deadline notification sound" ffmpeg yaru-theme-sound
  run_setup_tool deadline-notifications --config "$PA_DEADLINE_CONFIG" --non-interactive ||
    msg "WARN: the deadline overlay settings were not saved; its defaults apply"
  record_feature "deadline_notifications"
  _isc_mark_installed "deadline_notifications"
}

configure_deadline_notification_settings() {
  local args=(--config "$PA_DEADLINE_CONFIG")
  [ -n "${KBW_NOTIFICATION_RGB:-}" ] && args+=(--rgb "$KBW_NOTIFICATION_RGB")
  [ -n "${KBW_NOTIFICATION_CORNER:-}" ] && args+=(--corner "$KBW_NOTIFICATION_CORNER")
  if [ -z "${KBW_NOTIFICATION_RGB:-}${KBW_NOTIFICATION_CORNER:-}" ] && [ -r /dev/tty ]; then
    run_setup_tool deadline-notifications "${args[@]}" </dev/tty
  else
    args+=(--non-interactive)
    run_setup_tool deadline-notifications "${args[@]}"
  fi
}

deadline_notification_status() {
  # Reading the status never starts a build, so the component menu stays quick.
  run_as_target "$PROJECT_DIR/dist/kbw-setup" deadline-notifications \
    --config "$PA_DEADLINE_CONFIG" --status 2>/dev/null || printf 'defaults'
}

###############################################################################
# Optional feature: private Git-backed notes
###############################################################################
notes_privacy_warning() {
  printf '\033[31m%s\033[0m\n' "WARNING: Git-backed notes can push the text of your notes to GitHub."
  printf '\033[31m%s\033[0m\n' "The developer intends this repository to remain PRIVATE. Read the Notes Sync documentation before enabling it."
}

notes_config_set() {
  local key="$1" value="$2"
  run_as_target bash -c '
    file="$1"; key="$2"; value="$3"; mkdir -p "$(dirname "$file")"; touch "$file"
    awk -F= -v key="$key" "\$1 != key" "$file" > "$file.tmp"
    printf "%s=%s\n" "$key" "$value" >> "$file.tmp"; mv "$file.tmp" "$file"
  ' _ "$PA_NOTES_GIT_CONFIG" "$key" "$value"
}

# Read one key from the installer-owned notes-git config file.
notes_config_get() {
  awk -F= -v key="$1" '$1==key{print substr($0, length(key)+2)}' "$PA_NOTES_GIT_CONFIG" 2>/dev/null | tail -1
}

# Menu-time settings prompt: only capture and validate the repository name.
# No GitHub/network/git work happens here — provisioning is deferred to
# configure_git_notes when the selection is actually applied, so typing the
# name in the component menu is instant and side-effect free.
configure_git_notes_settings() {
  notes_privacy_warning
  # Selecting or editing this component means Git storage; mode stays
  # overridable (KBW_NOTES_MODE=local) for unattended runs that
  # need to switch back to the local fallback.
  local mode="${KBW_NOTES_MODE:-git}" repo="${KBW_NOTES_REPO:-}"
  if [[ "$mode" == "local" ]]; then
    run_setup_tool notes-storage \
      --mode local --repo-dir "$PA_NOTES_GIT_DIR" \
      --fallback "$PROJECT_DIR/notes.txt" --config "$PA_NOTES_GIT_CONFIG" || return $?
    restart_phrase_automation_service "notes storage"
    return 0
  fi
  # Prompt on the controlling terminal, not stdin: under the master installer
  # stdin is not a tty, but the user still must be able to type the private
  # repository name here — without it Git notes cannot work. Environment
  # overrides (set above) skip the prompt for unattended runs.
  if [[ -z "$repo" ]] && { exec 3<>/dev/tty; } 2>/dev/null; then
    printf 'Private GitHub repository name for notes (NAME or OWNER/NAME, empty cancels): ' >&3
    IFS= read -r repo <&3
    exec 3>&-
  fi
  [[ -n "$repo" ]] || { msg "Cancelled: a repository name is required for Git notes"; return 2; }
  [[ "$repo" =~ ^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)?$ ]] || {
    msg "ERROR: repository must be NAME or OWNER/NAME using safe GitHub characters"
    return 2
  }
  notes_config_set pending_repo "$repo"
  msg "Saved notes repository name '$repo' — it is created/cloned when the selection is applied."
}

git_notes_status() {
  local pending; pending="$(notes_config_get pending_repo)"
  if [[ -n "$pending" ]]; then
    printf 'pending: %s' "$pending"
  elif detect_git_notes; then
    local slug; slug="$(notes_config_get repo_slug)"
    printf 'private: %s' "${slug:-configured repo}"
  else
    printf 'local fallback'
  fi
}

# Provision the private repository for repo name $1: create it on GitHub (or
# clone it when it already exists), merge the full local notes.json into it
# without duplicates, and commit locally. The checkout directory is named
# exactly after the typed repository name (its NAME part) next to this repo.
provision_git_notes() {
  local repo="$1" dir
  dir="$(cd "$PROJECT_DIR/.." && pwd)/${repo##*/}"
  run_setup_tool notes-storage \
    --mode git --repo "$repo" --repo-dir "$dir" \
    --fallback "$PROJECT_DIR/notes.txt" --source-json "$PROJECT_DIR/notes.json" \
    --config "$PA_NOTES_GIT_CONFIG" || return $?
  # The daemon reads notes-git.conf only at startup; apply the new storage now.
  restart_phrase_automation_service "notes storage"
}

configure_git_notes() {
  install_apt_packages "Git-backed notes" git gh
  local pending; pending="$(notes_config_get pending_repo)"
  if [[ -z "$pending" ]] && ! detect_git_notes; then
    configure_git_notes_settings || return $?
    pending="$(notes_config_get pending_repo)"
  fi
  if [[ -n "$pending" ]]; then
    provision_git_notes "$pending" || return $?
  fi
  detect_git_notes || { msg "ERROR: Git notes component requires Git storage configuration"; return 2; }
  _isc_mark_installed "git_notes"
}

configure_notes_auto_commit() {
  detect_git_notes || { msg "ERROR: configure Git-backed notes first"; return 2; }
  notes_config_set auto_commit true
  _isc_mark_installed "notes_auto_commit"
  restart_phrase_automation_service "notes auto-commit"
}

configure_notes_auto_push() {
  detect_notes_auto_commit || { msg "ERROR: automatic push requires automatic commits"; return 2; }
  notes_privacy_warning
  notes_config_set auto_push true
  _isc_mark_installed "notes_auto_push"
  restart_phrase_automation_service "notes auto-push"
}

configure_notes_auto_pull() {
  detect_git_notes || { msg "ERROR: configure Git-backed notes first"; return 2; }
  notes_config_set auto_pull true
  _isc_mark_installed "notes_auto_pull"
  restart_phrase_automation_service "notes auto-pull"
}

###############################################################################
# Optional feature: clipboard name transformer (§tn)
###############################################################################
configure_name_transformer() {
  msg "Installing clipboard name transformer dependencies..."

  # §tn reads and rewrites the clipboard. Provide both the Wayland and X11
  # clipboard CLIs so the transformer works on either session type; it also
  # falls back to PyGObject/tkinter at runtime when neither is present.
  install_apt_packages "clipboard name transformer" wl-clipboard xclip
  record_feature "name_transformer"
  _isc_mark_installed "name_transformer"
}

###############################################################################
# Optional feature: AI terminal-command generation (§ac)
###############################################################################
# Copy only OPENROUTER_API_KEY into the repository-root .env that the local
# openrouter_client reads for §ac generation. Project-system-prompt generation
# uses the separately installed kitty-terminal-description CLI and its key file.
# Mirrors the kitty repo's key copy pattern so a source .env (e.g.
# agent_command_center) can hand over its key without leaking unrelated secrets.
# Idempotent: re-running never blanks an existing key, and a missing source
# leaves any already-present key untouched.
acc_checkout="${ACC_DIR:-$TARGET_HOME/projects/linux_agent_command_center}"
if [[ -z "${ACC_DIR:-}" && ! -d "$acc_checkout" && -d "$TARGET_HOME/projects/agent_command_center" ]]; then
  acc_checkout="$TARGET_HOME/projects/agent_command_center"
fi
KBW_OPENROUTER_SOURCE_ENV="${KBW_OPENROUTER_SOURCE_ENV:-$acc_checkout/.env}"
configure_api_commands() {
  msg "Enabling AI terminal-command generation (§ac)..."
  install_overlay_packages "api commands"

  # Provide the OpenRouter key from a source .env when one is present. The
  # §ac reads OPENROUTER_API_KEY from the environment or $PROJECT_DIR/.env
  # (see src/openrouter_client.py), while project prompts use the shared Kitty
  # CLI credential boundary. This copy remains intentionally scoped to §ac, and
  # copy-openrouter-key only writes that one variable, preserving any other
  # content already in the target .env.
  if [ -f "$KBW_OPENROUTER_SOURCE_ENV" ]; then
    if run_setup_tool copy-openrouter-key \
        "$KBW_OPENROUTER_SOURCE_ENV" "$PROJECT_DIR/.env" 2>/dev/null; then
      msg "Copied OPENROUTER_API_KEY from $KBW_OPENROUTER_SOURCE_ENV"
    else
      msg "NOTE: OPENROUTER_API_KEY was not copied (run the installer as the target user, or set KBW_OPENROUTER_SOURCE_ENV)."
    fi
  else
    msg "NOTE: no source .env at $KBW_OPENROUTER_SOURCE_ENV; set OPENROUTER_API_KEY in $PROJECT_DIR/.env for §ac to work."
  fi

  record_feature "api_commands"
  _isc_mark_installed "api_commands"
}

###############################################################################
# User-level setup: Python package install + tmux service
###############################################################################
# Resolve the review-overlay monitor placement: KBW_REVIEW_MONITOR
# override, an interactive prompt on the controlling terminal, or the default
# `vertical` (use primary if no portrait monitor is available). The value is
# forwarded to install_tmux_autostart.sh explicitly because run_as_target
# rebuilds a minimal environment; that script persists it in
# ~/.config/phrase-automation/env, which the user service loads via its
# EnvironmentFile line, so it can also be edited after installation.
# Parameters: none. Returns: 0 on success, 2 on an invalid override value.
configure_review_monitor_setting() {
  printf 'parameters=none\n'
  local value="${KBW_REVIEW_MONITOR:-}"
  if [ -z "$value" ] && { exec 3<>/dev/tty; } 2>/dev/null; then
    printf 'Review overlay monitor: vertical (default, falls back to primary) or primary [vertical]: ' >&3
    IFS= read -r value <&3
    exec 3>&-
  fi
  case "$value" in
    "") value="vertical" ;;
    primary|vertical) ;;
    *)
      msg "ERROR: KBW_REVIEW_MONITOR must be primary or vertical (got '$value')"
      printf '2\n' >&2
      return 2
      ;;
  esac
  KBW_REVIEW_MONITOR="$value"
  export KBW_REVIEW_MONITOR
  msg "Review overlay monitor placement: $value"
  printf '0\n'
}

# Install the C linker needed by the native build when none exists.
# Parameters: none. Returns: zero; a missing package is reported by the installer.
install_native_linker() {
  printf 'parameters=none\n' >&2
  if ! command -v cc >/dev/null 2>&1; then
    install_apt_packages "native tools" gcc libc6-dev
  fi
  printf '0\n' >&2
}

# Build the native tools the command line and the service depend on.
# Nothing installed or running has been changed when this fails.
# Parameters: none. Returns: zero with NATIVE_DIST set, or 1 when the build failed.
prepare_native_tools() {
  printf 'parameters=none\n' >&2
  local dist
  msg "Building native tools..."
  install_native_linker
  if ! dist="$(run_as_target bash "$PROJECT_DIR/scripts/build_rust_tools.sh")"; then
    msg "ERROR: the native tools could not be built. The installer stopped before component configuration or service restart; prerequisite packages, a bootstrapped Rust toolchain, and artifacts already published during this attempt may remain. Fix the build error above, then rerun install.sh."
    printf '1\n' >&2
    return 1
  fi
  NATIVE_DIST="${dist##*$'\n'}"
  printf '0\n' >&2
}

# Place the built pa command beside pa-python.
# Parameters: none; reads NATIVE_DIST. Returns: zero, or the failed file operation's status.
install_pa_command() {
  printf 'parameters=none\n' >&2
  local bin_dir="$TARGET_HOME/.local/bin"
  # The rename replaces the link left by releases whose pa was a Python script.
  run_as_target install -m 0755 "$NATIVE_DIST/pa" "$bin_dir/.pa.new" || return $?
  run_as_target mv -fT "$bin_dir/.pa.new" "$bin_dir/pa" || return $?
  printf '0\n' >&2
}

configure_user_setup() {
  msg "Setting up Linux Keyboard Workflows for user $TARGET_USER..."
  configure_review_monitor_setting

  local uv_bin="$TARGET_HOME/.local/bin/uv"
  if [ -x "$uv_bin" ]; then
    msg "Installing the pa command via uv..."
    run_as_target "$uv_bin" tool install --force --editable "$PROJECT_DIR"
  elif command -v uv >/dev/null 2>&1; then
    msg "Installing the pa command via uv..."
    run_as_target "$(command -v uv)" tool install --force --editable "$PROJECT_DIR"
  else
    msg "Installing the pa command via pip3..."
    run_as_target python3 -m pip install --user --editable "$PROJECT_DIR"
  fi

  install_pa_command || return $?
  configure_archive_prerequisites || return $?
  run_as_target env PATH="$TARGET_HOME/.local/bin:$PATH" bash -c \
    'command -v pa >/dev/null 2>&1' || {
      echo "Error: pa command was not installed into $TARGET_HOME/.local/bin"
      exit 1
    }

  # Set up tmux service autostart
  if [ -f "$PROJECT_DIR/src/install_tmux_autostart.sh" ]; then
    msg "Installing tmux autostup service..."
    run_as_target env "KBW_REVIEW_MONITOR=${KBW_REVIEW_MONITOR:-}" \
      bash "$PROJECT_DIR/src/install_tmux_autostart.sh" || {
      msg "WARN: tmux autostart setup failed (continuing)"
    }
  else
    msg "WARN: install_tmux_autostart.sh not found — skipping tmux service setup"
  fi
}

# Remove native programs that the shared library replaced. An older running service still
# starts them, so they go only after that service has restarted on the current code.
# Parameters: none. Returns: 0; a failed restart keeps the programs and prints a warning.
remove_replaced_programs() {
  printf 'parameters=none\n' >&2
  local program stale=()
  for program in kbw-help kbw-shortcuts kbw-similar kbw-date-phrase; do
    [ ! -e "$PROJECT_DIR/dist/$program" ] || stale+=("$PROJECT_DIR/dist/$program")
  done
  if [ "${#stale[@]}" -gt 0 ]; then
    if run_as_target systemctl --user restart phrase-automation-tmux.service; then
      run_as_target rm -f -- "${stale[@]}" || msg "WARN: could not remove replaced programs: ${stale[*]}"
    else
      msg "WARN: the service could not be restarted; replaced programs stay until the next install"
    fi
  fi
  printf '0\n' >&2
}

###############################################################################
# Core setup
###############################################################################
# Validate ACC and build the native tools before migrating or installing Phrase Automation state.
# Parameters: none. Returns: 0 on success or the failed step's status.
configure_core_setup() {
  printf 'parameters=none\n' >&2
  msg "Checking Agent Command Center worktree lag dependency..."
  # Fail before configuration, package, input or service changes.
  # The master installation chain installs ACC first; a standalone checkout
  # can use ACC_DIR without copying ACC's implementation.
  if ! run_as_target env ACC_DIR="${ACC_DIR:-}" PYTHONPATH="$PROJECT_DIR" python3 -c \
      'from src.notes.worktree_behind import WorktreeBehindCache, compute_behind_count'; then
    printf '1\n' >&2
    return 1
  fi
  prepare_native_tools || { printf '1\n' >&2; return 1; }
  remove_legacy_speech_to_text_state
  msg "Installing Linux Keyboard Workflows core..."
  configure_input_permissions
  configure_user_setup
  remove_replaced_programs
  printf '0\n' >&2
  return 0
}

###############################################################################
# Component selection runtime and manifest
###############################################################################
# The manifest maps each component id to a configure_* function defined above.
# Load the shared installer component framework. Its single source of truth is
# the linux_installation_scripts_functions repository (cloned as a sibling by
# installation_scripts, or downloaded on demand) -- no per-repo vendored copy.
# Generated by the shared framework owner; works without sibling downloads.
source "$SCRIPT_DIR/.installer-support/bootstrap.sh"
isc_activate_components
source "$SCRIPT_DIR/installer/components.sh"

###############################################################################
# Main
###############################################################################
# Apply prepared optional changes with the same consent rule as CLI selection.
# Parameters: none. Returns: common plan status.
apply_optional_plan() {
  printf 'parameters=none\n' >&2
  local id rc
  if [[ "$ISC_PLAN_ACTION" == install ]]; then
    if [[ "$ISC_ARGUMENT_ORIGIN" == strict ]]; then
      for id in "${ISC_PLAN_APPLY_IDS[@]}"; do
        if [[ "$id" == key_logging ]]; then KBW_KEY_LOGGING_EXPLICIT_SELECTION=1; fi
      done
    fi
    sync_feature_flags
  fi
  _isc_apply_plan "$ISC_ARGUMENT_ORIGIN"; rc=$?
  printf '%s\n' "$rc" >&2
  return "$rc"
}

# Apply optional components independently through the complete shared parser.
# Parameters: $@ - raw optional installer arguments. Returns: selected operation status.
run_optional_components() {
  printf 'arguments=%s\n' "$*" >&2
  local rc
  isc_parse_arguments "$@" || { rc=$?; printf '%s\n' "$rc" >&2; return "$rc"; }
  case "$ISC_ARGUMENT_MODE" in
    --*|uninstall) _isc_apply_request "$ISC_ARGUMENT_MODE" "$ISC_ARGUMENT_ORIGIN" "$ISC_ARGUMENT_CONFIG" "$ISC_ARGUMENT_AUTH" "${ISC_ARGUMENT_IDS[@]}"; rc=$? ;;
    *)
      isc_plan_install || { rc=$?; printf '%s\n' "$rc" >&2; return "$rc"; }
      apply_optional_plan; rc=$?
      ;;
  esac
  printf '%s\n' "$rc" >&2
  return "$rc"
}

# Remove state left by versions that exposed the removed voice-activation
# component. This runs only for real installs; query commands remain side-effect
# free through the dispatch below.
remove_legacy_speech_to_text_state() {
  msg "Removing legacy speech-to-text activation state"
  forget_feature speech_to_text
  _isc_clear_receipt "speech_to_text" || true
}

# Plan the accepted request before migrations, core setup and optional effects.
# Parameters: $@ - already parsed installer arguments. Returns: zero on completion or cancellation.
main() {
  printf 'arguments=%s\n' "$*" >&2
  isc_plan_install
  if [[ "$ISC_PLAN_ACTION" == cancel ]]; then printf '0\n' >&2; return 0; fi
  msg "=== Linux Keyboard Workflows Setup ==="
  if [[ "$ISC_PLAN_ACTION" == install ]]; then
    configure_core_setup
  fi
  apply_optional_plan
  report_sudo_required
  msg "=== Linux Keyboard Workflows Setup Complete ==="
  printf '0\n' >&2
  return 0
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  # Validate the complete request and route maintenance before core mutations.
  if isc_route_readonly_args "$@"; then exit $?; fi
  main "$@"
fi
