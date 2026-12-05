"""Tests for shared Bash logging helpers used by service scripts."""

import subprocess
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_shell_log_helper_mirrors_to_file_and_stdout(tmp_path):
    """pa_log should mirror service diagnostics to the selected repo log file."""
    script = f"""
set -euo pipefail
PROJECT_DIR={tmp_path}
source {PROJECT_ROOT / "src" / "logging.sh"}
pa_log "service started"
"""

    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)

    assert "service started" in result.stdout
    log_text = (tmp_path / ".log" / "phrase_automation_service.log").read_text(encoding="utf-8")
    assert "service started" in log_text


def test_shell_log_helper_uses_custom_file(tmp_path):
    """pa_log should respect LOG_FILE when a script owns a specific sink."""
    script = f"""
set -euo pipefail
PROJECT_DIR={tmp_path}
LOG_FILE={tmp_path / ".log" / "custom.log"}
source {PROJECT_ROOT / "src" / "logging.sh"}
pa_log "custom sink"
"""

    subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True)

    assert "custom sink" in (tmp_path / ".log" / "custom.log").read_text(encoding="utf-8")
