"""Tests for the installer-owned deadline notification configurator."""

import json
import subprocess
import sys
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "configure_deadline_notifications.py"


def test_noninteractive_configurator_writes_rgb_and_corner(tmp_path):
    path = tmp_path / "deadline.json"

    subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--config",
            str(path),
            "--rgb",
            "12,34,56",
            "--corner",
            "bottom-right",
            "--non-interactive",
        ],
        check=True,
    )

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "rgb": [12, 34, 56],
        "corner": "bottom-right",
        "poll_seconds": 15,
    }


def test_noninteractive_rerun_preserves_existing_values(tmp_path):
    path = tmp_path / "deadline.json"
    path.write_text(
        json.dumps({"rgb": [1, 2, 3], "corner": "top-left", "duration_seconds": 4}),
        encoding="utf-8",
    )

    subprocess.run(
        [sys.executable, str(SCRIPT), "--config", str(path), "--non-interactive"],
        check=True,
    )

    config = json.loads(path.read_text(encoding="utf-8"))
    assert config["rgb"] == [1, 2, 3]
    assert config["corner"] == "top-left"
    assert "duration_seconds" not in config
