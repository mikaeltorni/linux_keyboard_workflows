"""Tests for src/hotkey_config_loader.py — HotkeyConfig and HotkeyConfigLoader."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from evdev import ecodes

from src.hotkey_binding import HotkeyBinding
from src.hotkey.config_loader import HotkeyConfig, HotkeyConfigLoader
from src.sequence_generator import SequenceGenerator


class TestHotkeyConfig:
    """Test suite for the HotkeyConfig dataclass."""

    def test_init_with_all_fields(self):
        """HotkeyConfig should initialize with all provided fields."""
        binding = HotkeyBinding(sequence="§", action="command", description="Test")
        config = HotkeyConfig(
            section_keycodes=[ecodes.KEY_GRAVE],
            section_chars=["`"],
            bindings=[binding],
        )
        assert len(config.section_keycodes) == 1
        assert len(config.section_chars) == 1
        assert len(config.bindings) == 1
        assert config.bindings[0] == binding

    def test_init_defaults_not_applicable(self):
        """HotkeyConfig has no defaults — all fields are required."""
        with pytest.raises(TypeError):
            HotkeyConfig()


class TestHotkeyConfigLoader:
    """Test suite for the HotkeyConfigLoader class."""

    @pytest.fixture
    def mock_logger(self):
        """Provide a mock logger for testing."""
        return MagicMock()

    def test_init_defaults(self, tmp_path, mock_logger):
        """HotkeyConfigLoader should use sensible defaults when no arguments provided."""
        loader = HotkeyConfigLoader(
            default_filename="test_config.json",
            projects_root=tmp_path,
            root_sequence="w",
            logger=mock_logger,
        )
        assert loader.default_filename == "test_config.json"
        assert loader.root_sequence == "w"

    def test_load_falls_back_to_defaults_on_missing_file(self, tmp_path, mock_logger):
        """HotkeyConfigLoader should return defaults when config file is missing."""
        config_file = tmp_path / "nonexistent.json"
        loader = HotkeyConfigLoader(
            default_filename="nonexistent.json",
            projects_root=tmp_path,
            logger=mock_logger,
        )
        config = loader.load(config_path=str(config_file))

        assert isinstance(config.section_keycodes, list)
        assert isinstance(config.section_chars, list)
        assert isinstance(config.bindings, list)

    def test_load_parses_valid_config(self, tmp_path, mock_logger):
        """HotkeyConfigLoader should parse a valid config file."""
        config_data = {
            "section_keycodes": ["KEY_GRAVE"],
            "section_chars": ["`", "§"],
            "bindings": [
                {"sequence": "§", "action": "command", "description": "Test", "command": "echo hi"},
            ],
        }
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps(config_data))

        loader = HotkeyConfigLoader(
            default_filename="config.json",
            projects_root=tmp_path,
            logger=mock_logger,
        )
        config = loader.load()

        assert len(config.section_keycodes) == 1
        assert ecodes.KEY_GRAVE in config.section_keycodes
        assert "`" in config.section_chars
        assert "§" in config.section_chars
        assert len(config.bindings) >= 1  # At least the configured binding + auto bindings

    def test_default_config_contains_system_status_monitor_shortcut(self):
        """default.json should provide a stable shortcut for the status monitor repo."""
        config_data = json.loads(Path("default.json").read_text(encoding="utf-8"))

        binding = next(
            item for item in config_data["bindings"]
            if item.get("sequence") == "csm"
        )

        assert binding["action"] == "change_directory"
        assert binding["path"] == "/home/mk/projects/linux_taskbar_monitor"
        assert binding["project_name"] == "linux_taskbar_monitor"

    def test_default_config_includes_missing_project_shortcuts(self):
        """default.json should include explicit shortcuts for the new project folders."""
        config_data = json.loads(Path("default.json").read_text(encoding="utf-8"))
        bindings_by_sequence = {
            item["sequence"]: item for item in config_data["bindings"]
        }

        expected_bindings = {
            "clsb": {
                "sequence": "clsb",
                "description": "Open Claude Code Status Bar project",
                "action": "change_directory",
                "path": "/home/mk/projects/claude_code_status_bar",
                "project_name": "claude_code_status_bar",
                "group": "LINUX_INSTALLATION_SCRIPTS",
            },
            "ctwc": {
                "sequence": "ctwc",
                "description": "Open linux_taskbar_window_count directory",
                "action": "change_directory",
                "path": "/home/mk/projects/linux_taskbar_window_count",
                "project_name": "linux_taskbar_window_count",
                "group": "LINUX_INSTALLATION_SCRIPTS",
            },
        }

        for sequence, expected in expected_bindings.items():
            binding = bindings_by_sequence.get(sequence)
            assert binding is not None
            assert binding == expected
            if "path" in expected:
                assert Path(expected["path"]).is_dir()

    def test_static_change_directory_sequences_are_prefix_safe(self):
        """Explicit change-directory shortcuts should not be prefix-compatible."""
        config_data = json.loads(Path("default.json").read_text(encoding="utf-8"))
        sequences = {
            item["sequence"] for item in config_data["bindings"]
            if item.get("action") == "change_directory"
        }

        generator = SequenceGenerator()
        assert sequences
        for sequence in sequences:
            reserved_sequences = sequences - {sequence}
            assert not generator.has_prefix_conflict(sequence, reserved_sequences)

    def test_default_config_has_clear_descriptions_for_every_shortcut(self):
        """Every static shortcut keeps its intended user-facing description.

        Parameters: self - hotkey config test case.
        Returns: None.
        """
        print(f"self={self}")
        config_data = json.loads(Path("default.json").read_text(encoding="utf-8"))
        descriptions = {
            item["sequence"]: item["description"]
            for item in config_data["bindings"]
        }

        for sequence, description in descriptions.items():
            assert description.strip(), f"binding {sequence} has no description"

        static_descriptions = {
            "ac": "Generate a terminal command via AI (§ac)",
            "d": "Show loaded devbuild commit, branch, and worktree",
            "cac": "Open Agent Command Center project",
            "casb": "Open Agentic Coding CLI Status Bar project",
            "cat": "Open automatic window tiling project",
            "clsb": "Open Claude Code Status Bar project",
            "ccc": "Open Linux Codex Claude Code setup project",
            "ccs": "Open Linux configuration setup project",
            "chs": "Open Linux hotkey setup project",
            "cis": "Open Linux installations setup project",
            "cm": "Open installation scripts project",
            "cpa": "Open Linux Keyboard Workflows project",
            "cps": "Open Linux programming setup project",
            "cif": "Open Linux installation scripts functions project",
            "chw": "Open Linux hotkey window tools project",
            "cwmh": "Open Linux monitor window hotkeys project",
            "ckt": "Open Linux kitty terminal description project",
            "cta": "Open Linux Codex Claude Code TTS announcements project",
            "culk": "Open Linux LUKS configuration project",
            "cla": "Open LM Studio local agents project",
            "csm": "Open system status monitor project",
            "cws": "Open Linux workspaces setup project",
            "ki": "Open a kitty terminal running a command",
            "scp": "Save a command for the focused project",
            "scg": "Save a command globally",
            "km": "Open kitty terminals per subfolder running a command",
            "ks": "Open split kitty terminals per project with cca/ca",
            "pam": "Attach to Phrase Automation tmux session",
            "par": "Restart Phrase Automation service",
            "pp": "Open programming prompts project",
            "psp": "Open GPT project system prompts",
            "ctwc": "Open linux_taskbar_window_count directory",
            "tn": "Format clipboard text as an identifier",
            "tw": "Show ACC linked worktrees for the current sessions",
            "wao": "Open Work Assistant OS project",
            "za": "Fast 7z-archive the current directory (timestamped, to parent)",
            "zt": "7z-test the archives for the current directory",
        }

        cpa = next(item for item in config_data["bindings"] if item["sequence"] == "cpa")
        assert cpa["action"] == "change_directory"
        assert Path(cpa["path"]).name == cpa["project_name"] == "linux_keyboard_workflows"

        tw = next(item for item in config_data["bindings"] if item.get("sequence") == "tw")
        assert "t" in tw["sequence"]
        assert tw["action"] == "show_worktrees"
        assert tw["command"] == "acc-session-worktrees"

        missing = sorted(set(static_descriptions) - set(descriptions))
        assert not missing, f"static shortcuts dropped from default.json: {missing}"
        assert {
            sequence: descriptions[sequence] for sequence in static_descriptions
        } == static_descriptions
        print(None)

    def test_load_handles_invalid_json(self, tmp_path, mock_logger):
        """HotkeyConfigLoader should fall back to defaults on invalid JSON."""
        config_file = tmp_path / "config.json"
        config_file.write_text("not valid json {{{")

        loader = HotkeyConfigLoader(
            default_filename="config.json",
            projects_root=tmp_path,
            logger=mock_logger,
        )
        config = loader.load()

        # Should return defaults, not raise an exception
        assert isinstance(config.section_keycodes, list)
        assert isinstance(config.bindings, list)

    def test_parse_section_keycodes_int(self):
        """_parse_section_keycodes should handle integer input."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        result = loader._parse_section_keycodes(96)  # KEY_GRAVE
        assert isinstance(result, list)
        assert len(result) == 1

    def test_parse_section_keycodes_string(self):
        """_parse_section_keycodes should handle string input."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        result = loader._parse_section_keycodes("KEY_GRAVE")
        assert isinstance(result, list)
        assert ecodes.KEY_GRAVE in result

    def test_parse_section_keycodes_list(self):
        """_parse_section_keycodes should handle list input."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        result = loader._parse_section_keycodes(["KEY_GRAVE", "KEY_A"])
        assert isinstance(result, list)
        assert ecodes.KEY_GRAVE in result
        assert ecodes.KEY_A in result

    def test_parse_bindings_empty(self):
        """_parse_bindings should return empty list for empty input."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        result = loader._parse_bindings([])
        assert result == []

    def test_build_binding_valid(self):
        """_build_binding should create a valid HotkeyBinding from dict."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {
            "sequence": "§",
            "action": "command",
            "description": "Test",
            "command": "echo hi",
        }
        binding = loader._build_binding(entry)
        assert isinstance(binding, HotkeyBinding)
        assert binding.sequence == "§"
        assert binding.action == "command"

    def test_build_binding_missing_sequence_returns_none(self):
        """_build_binding should return None when sequence is missing."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {"action": "command", "description": "Test"}
        result = loader._build_binding(entry)
        assert result is None

    def test_build_binding_missing_action_returns_none(self):
        """_build_binding should return None when action is missing."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {"sequence": "§", "description": "Test"}
        result = loader._build_binding(entry)
        assert result is None

    def test_build_binding_change_directory_without_path_returns_none(self):
        """_build_binding should return None for change_directory without path."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {"sequence": "§", "action": "change_directory", "description": "Test"}
        result = loader._build_binding(entry)
        assert result is None

    def test_build_binding_type_command_without_command_returns_none(self):
        """_build_binding should return None for type_command without command."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {"sequence": "§", "action": "type_command", "description": "Test"}
        result = loader._build_binding(entry)
        assert result is None

    def test_build_binding_launch_command_without_command_returns_none(self):
        """_build_binding should return None for launch_command without command."""
        mock_logger = MagicMock()
        loader = HotkeyConfigLoader(logger=mock_logger)
        entry = {"sequence": "1", "action": "launch_command", "description": "Test"}
        result = loader._build_binding(entry)
        assert result is None


def test_excluded_projects_stay_out_of_explicit_and_automatic_shortcuts(tmp_path):
    """Exclude a retired repository while keeping other directory shortcuts.

    Parameters: tmp_path - isolated project root and configuration.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    retired = tmp_path / "pxpipe"
    kept = tmp_path / "retained"
    retired.mkdir()
    kept.mkdir()
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({
        "excluded_project_paths": ["pxpipe"],
        "bindings": [{"sequence": "px", "action": "change_directory", "path": str(retired), "project_name": "pxpipe"}],
    }))
    loader = HotkeyConfigLoader(projects_root=tmp_path, logger=MagicMock())
    result = loader.load(str(config_path))
    paths = {str(Path(binding.path).resolve()) for binding in result.bindings if binding.path}
    assert str(retired.resolve()) not in paths
    assert str(kept.resolve()) in paths
    assert not any(binding.sequence == "px" for binding in result.bindings)
    config_path.write_text(json.dumps({"excluded_project_paths": [str(retired)], "bindings": []}))
    result = loader.load(str(config_path))
    assert not any(binding.path and Path(binding.path).resolve() == retired for binding in result.bindings)
    print(None)


@pytest.mark.parametrize("invalid", ["pxpipe", [None], [""], [7]])
def test_excluded_project_paths_reject_malformed_configuration(tmp_path, invalid):
    """Reject malformed retirement rules instead of silently rediscovering a project.

    Parameters: tmp_path - isolated project root; invalid - malformed path-list input.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}, invalid={invalid}")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"excluded_project_paths": invalid}))
    loader = HotkeyConfigLoader(projects_root=tmp_path, logger=MagicMock())
    with pytest.raises(ValueError, match="excluded_project_paths"):
        loader.load(str(config_path))
    print(None)


def test_default_configuration_retires_pxpipe_from_shortcuts():
    """Keep Pxpipe out of shipped explicit and automatically generated shortcuts.

    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    data = json.loads(Path("default.json").read_text())
    assert "pxpipe" in data.get("excluded_project_paths", [])
    assert not any(row.get("project_name") == "pxpipe" for row in data["bindings"])
    print(None)
