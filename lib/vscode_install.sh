#!/usr/bin/env bash
# vscode_install.sh — VS Code CLI provisioning for Ctrl+E external note editing.
#
# Sourced from install.sh after msg/run_as_target helpers exist.
# Depends on: msg, is_root, note_sudo_required, install_apt_packages (optional).

# detect_vscode_code — true when the VS Code ``code`` CLI is on PATH.
detect_vscode_code() {
  command -v code >/dev/null 2>&1
}

# install_vscode_for_notes — ensure VS Code is available for Ctrl+E note editing.
# Tries the distro ``code`` package when root, otherwise records sudo guidance and
# tells the user to install VS Code manually. Never aborts the installer.
install_vscode_for_notes() {
  if detect_vscode_code; then
    msg "VS Code CLI already present for Ctrl+E note editing"
    return 0
  fi

  if is_root && command -v apt-get >/dev/null 2>&1; then
    install_apt_packages "VS Code note editing" code || true
    if detect_vscode_code; then
      msg "VS Code CLI installed for Ctrl+E note editing"
      return 0
    fi
  elif ! is_root; then
    note_sudo_required "install VS Code (code package or .deb from https://code.visualstudio.com/)"
  fi

  msg "VS Code is not installed — install it from https://code.visualstudio.com/ to use Ctrl+E note editing"
  return 0
}