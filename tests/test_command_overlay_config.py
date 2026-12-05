"""Tests for config parsing of sound and command_overlay binding fields."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from src.hotkey.config_loader import HotkeyConfigLoader  # noqa: E402


def _load(tmp_path, data):
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(data), encoding="utf-8")
    # Point feature resolution at a missing file so the test never reads this
    # machine's real enabled_features selection (missing file = all features on).
    os.environ["PHRASE_AUTOMATION_COMPONENTS_FILE"] = str(tmp_path / "no-features")
    try:
        loader = HotkeyConfigLoader()
        return loader.load(str(config_file))
    finally:
        del os.environ["PHRASE_AUTOMATION_COMPONENTS_FILE"]


def test_binding_sound_field_is_parsed(tmp_path):
    config = _load(tmp_path, {
        "bindings": [
            {"sequence": "x", "action": "type_command", "command": "ls", "sound": "sounds/command.mp3"},
        ],
    })
    binding = next(b for b in config.bindings if b.sequence == "x")
    assert binding.sound == "sounds/command.mp3"


def test_command_overlay_binding_fields_are_parsed(tmp_path):
    config = _load(tmp_path, {
        "bindings": [
            {
                "sequence": "ki",
                "action": "command_overlay",
                "description": "Kitty instance",
                "script": "scripts/kitty_single_launcher.py",
                "overlay_color": "rgba(255, 111, 60, 0.9)",
                "sound": "sounds/kitten.mp3",
            },
        ],
    })
    binding = next(b for b in config.bindings if b.sequence == "ki")
    assert binding.action == "command_overlay"
    assert binding.script == "scripts/kitty_single_launcher.py"
    assert binding.overlay_color == "rgba(255, 111, 60, 0.9)"
    assert binding.sound == "sounds/kitten.mp3"


def test_command_overlay_without_script_is_skipped(tmp_path):
    config = _load(tmp_path, {
        "bindings": [
            {"sequence": "ki", "action": "command_overlay"},
        ],
    })
    assert all(b.sequence != "ki" for b in config.bindings)


def test_default_sound_is_parsed(tmp_path):
    config = _load(tmp_path, {"default_sound": "sounds/command.mp3", "bindings": []})
    assert config.default_sound == "sounds/command.mp3"


def test_default_sound_missing_yields_none(tmp_path):
    config = _load(tmp_path, {"bindings": []})
    assert config.default_sound is None


def test_repo_default_json_defines_ki_and_km():
    """The shipped default.json must define the §ki and §km kitty bindings."""
    data = json.loads(Path("default.json").read_text(encoding="utf-8"))
    by_sequence = {b["sequence"]: b for b in data["bindings"]}
    ki = by_sequence["ki"]
    km = by_sequence["km"]
    assert ki["action"] == "command_overlay"
    assert km["action"] == "command_overlay"
    assert ki["sound"].endswith("kitten.mp3")
    assert km["sound"].endswith("kitten.mp3")
    assert ki["overlay_color"] != km["overlay_color"]
    assert ki["script"] != km["script"]
    assert data.get("default_sound")


def test_command_overlay_base_dir_is_parsed(tmp_path):
    config = _load(tmp_path, {
        "bindings": [
            {
                "sequence": "ki",
                "action": "command_overlay",
                "script": "scripts/kitty_single_launcher.py",
                "base_dir": "/home/mk/projects",
            },
        ],
    })
    binding = next(b for b in config.bindings if b.sequence == "ki")
    assert binding.base_dir == "/home/mk/projects"


def test_command_overlay_clean_git_commands_are_parsed(tmp_path):
    config = _load(tmp_path, {
        "bindings": [
            {
                "sequence": "km",
                "action": "command_overlay",
                "script": "scripts/kitty_multi_launcher.py",
                "skip_clean_git_for_commands": ["custom-commit", "other-commit"],
            },
        ],
    })
    binding = next(b for b in config.bindings if b.sequence == "km")
    assert binding.skip_clean_git_for_commands == (
        "custom-commit",
        "other-commit",
    )


def test_repo_default_json_uses_projects_base_dir():
    """§ki and §km must target the projects folder via base_dir."""
    data = json.loads(Path("default.json").read_text(encoding="utf-8"))
    by_sequence = {b["sequence"]: b for b in data["bindings"]}
    assert by_sequence["ki"]["base_dir"] == "$HOME/projects"
    assert by_sequence["km"]["base_dir"] == "$HOME/projects"
    assert by_sequence["km"]["skip_clean_git_for_commands"] == [
        "cac",
        "ccc",
        "clac",
        "qac",
        "ocac",
        "oac",
        "nac",
    ]


def test_command_variable_prefix_is_parsed(tmp_path):
    config = _load(tmp_path, {"command_variable_prefix": "$", "bindings": []})
    assert config.command_variable_prefix == "$"


def test_command_variable_prefix_defaults_to_section_char(tmp_path):
    config = _load(tmp_path, {"bindings": []})
    assert config.command_variable_prefix == "§"
