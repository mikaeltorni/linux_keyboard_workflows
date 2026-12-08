#!/usr/bin/env bash
set -euo pipefail

TARGET_USER="${1:-${SUDO_USER:-${USER}}}"
UINPUT_GROUP="uinput"
# Overridable so tests can redirect the rule file; production leaves it unset.
RULE_PATH="${RULE_PATH:-/etc/udev/rules.d/99-phrase-automation-input.rules}"

# Ensure the script is running with permission to change device access.
require_root() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "Please run with sudo: sudo $0 ${TARGET_USER}"
    exit 1
  fi
}

# Create groups and add the target user to the groups used by the udev rule.
configure_groups() {
  groupadd -f "$UINPUT_GROUP"
  usermod -aG "$UINPUT_GROUP" "$TARGET_USER"

  if getent group input >/dev/null 2>&1; then
    usermod -aG input "$TARGET_USER" || true
  fi
}

# Install udev rules for the virtual keyboard device and readable input events.
write_udev_rule() {
  cat >"$RULE_PATH" <<EOF
KERNEL=="uinput", GROUP="${UINPUT_GROUP}", MODE="0660", TAG+="uaccess", OPTIONS+="static_node=uinput", RUN+="/usr/bin/setfacl -m u:${TARGET_USER}:rw \$env{DEVNAME}"
SUBSYSTEM=="input", KERNEL=="event*", MODE="0660", TAG+="uaccess", RUN+="/usr/bin/setfacl -m u:${TARGET_USER}:rw \$env{DEVNAME}"
EOF
}

# Load uinput and ask udev to re-apply the new rule.
reload_udev_rules() {
  modprobe uinput || true
  udevadm control --reload-rules || true
  udevadm trigger --subsystem-match=misc || true
  udevadm trigger --subsystem-match=input || true
}

# Apply immediate access to the current /dev/uinput node when it already exists.
apply_current_uinput_permissions() {
  if [ ! -e /dev/uinput ]; then
    return
  fi

  chgrp "$UINPUT_GROUP" /dev/uinput || true
  chmod 0660 /dev/uinput || true

  if command -v setfacl >/dev/null 2>&1; then
    setfacl -m "u:${TARGET_USER}:rw" /dev/uinput || true
  fi
}

# Apply immediate read/write access to current input event nodes.
apply_current_input_permissions() {
  if ! command -v setfacl >/dev/null 2>&1; then
    echo "WARNING: setfacl is not installed; input access may require logging out and back in."
    return
  fi

  local event_node
  for event_node in /dev/input/event*; do
    [ -e "$event_node" ] || continue
    setfacl -m "u:${TARGET_USER}:rw" "$event_node" || true
  done
}

# Configure persistent and immediate permissions for phrase automation input IO.
# INPUT_PERMISSIONS makes the step optional: unset or "on" (default) installs the
# udev rule plus the group/setfacl changes; "off" skips all of it with a warning
# because input interception will not work without them. Any other value is
# rejected fail-closed: non-zero exit and nothing is changed. require_root still
# gates first, so non-root invocations are always rejected.
configure_input_permissions() {
  require_root
  local setting="${INPUT_PERMISSIONS-on}"
  setting="${setting,,}"
  case "$setting" in
    on)
      ;;
    off)
      echo "WARNING: INPUT_PERMISSIONS=off: skipping udev input permissions for '$TARGET_USER'; input interception (reading /dev/input/event* and /dev/uinput) will NOT work." >&2
      return 0
      ;;
    *)
      echo "ERROR: INPUT_PERMISSIONS must be \"on\" or \"off\" (got \"$INPUT_PERMISSIONS\"); refusing to change input device permissions." >&2
      return 1
      ;;
  esac
  configure_groups
  write_udev_rule
  reload_udev_rules
  apply_current_uinput_permissions
  apply_current_input_permissions
}

configure_input_permissions
