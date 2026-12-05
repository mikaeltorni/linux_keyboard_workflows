#!/usr/bin/env bash
# components.sh - Component manifest for Linux Keyboard Workflows.
#
# Maps each phrase-automation component to the configure_* function (defined in
# install.sh) that performs it. install.sh defines those functions, sources this
# manifest, then routes execution through component_main from
# component_runtime.sh.
#
# Entry format: "id|label|default(on/off)|function".

# Keep the existing receipt namespace across the checkout move.
ISC_REPO_NAME="phrase_automation"
ISC_REPO_LABEL="Phrase automation hotkey service"

# The installer resets the optional-feature flag file immediately before running
# the selected optional components, so the recorded set always matches exactly
# the components selected on this run.
ISC_PREFLIGHT=""
ISC_POSTFLIGHT=""

# The installer runs the core setup (input permissions, the pa command, and the
# tmux service) before entering component selection. This manifest exposes only
# independently selectable optional features; each installs its own dependencies
# and records a runtime flag (src/feature_flags.py), so the core keeps working no
# matter which features are deselected.
ISC_COMPONENTS=(
  "sequence_overlay|On-screen sequence overlay (GTK)|on|configure_sequence_overlay|detect_sequence_overlay|uninstall_sequence_overlay"
  "sound_effects|Command sound effects (ffmpeg/ffplay)|on|configure_sound_effects|detect_sound_effects|uninstall_sound_effects"
  "kitty_overlays|Kitty commands §ki/§km/§ks and clipboard clone §gcl|on|configure_kitty_overlays|detect_kitty_overlays|uninstall_kitty_overlays"
  "notes_overlay|§ notes overlay (§ + arrow keys)|on|configure_notes_overlay|detect_notes_overlay|uninstall_notes_overlay"
  "deadline_notifications|Deadline notification overlay|on|configure_deadline_notifications|detect_deadline_notifications|uninstall_deadline_notifications|Notes|notes_overlay|configure_deadline_notification_settings|deadline_notification_status"
  "git_notes|Git-backed notes storage (private GitHub repo)|off|configure_git_notes|detect_git_notes|uninstall_git_notes|Notes|notes_overlay|configure_git_notes_settings|git_notes_status|select_configure"
  "notes_auto_commit|Automatically commit notes changes|off|configure_notes_auto_commit|detect_notes_auto_commit|uninstall_notes_auto_commit|Notes|git_notes"
  "notes_auto_push|Automatically push notes commits|on|configure_notes_auto_push|detect_notes_auto_push|uninstall_notes_auto_push|Notes|git_notes,notes_auto_commit"
  "notes_auto_pull|Automatically pull notes updates|on|configure_notes_auto_pull|detect_notes_auto_pull|uninstall_notes_auto_pull|Notes|git_notes"
  "name_transformer|Clipboard name transformer §tn (wl-clipboard/xclip)|on|configure_name_transformer|detect_name_transformer|uninstall_name_transformer"
  "api_commands|AI terminal-command generation §ac (OpenRouter qwen Flash)|on|configure_api_commands|detect_api_commands|uninstall_api_commands"
  "devbuild|Developer §d loaded commit overlay (GTK)|off|configure_devbuild|detect_devbuild|uninstall_devbuild"
  "key_logging|Developer key-event logging (SECURITY: records typed keys locally)|off|configure_key_logging|detect_key_logging|uninstall_key_logging|Development"
)
