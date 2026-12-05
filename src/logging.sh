#!/usr/bin/env bash
# Shared best-effort logging for phrase_automation Bash service scripts.
#
# Source this file after PROJECT_DIR is set. Scripts may set LOG_FILE first to
# choose a specific sink; otherwise diagnostics go to .log/phrase_automation_service.log.

: "${PROJECT_DIR:=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
: "${LOG_DIR:=${PROJECT_DIR}/.log}"
: "${LOG_FILE:=${LOG_DIR}/phrase_automation_service.log}"

pa_log() {
  local message="$*"
  local timestamp
  timestamp="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

  if mkdir -p "$LOG_DIR" 2>/dev/null; then
    printf '%s %s\n' "$timestamp" "$message" | tee -a "$LOG_FILE"
  else
    printf '%s %s\n' "$timestamp" "$message"
  fi
}
