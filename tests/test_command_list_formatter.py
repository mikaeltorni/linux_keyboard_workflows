"""Tests for src/command_list_formatter.py — format_command_list."""

from unittest.mock import MagicMock

import pytest

from src.command_list_formatter import format_command_list
from src.hotkey_binding import HotkeyBinding


class TestFormatCommandList:
    """Test suite for format_command_list function."""

    def test_format_command_list_includes_project_name(self, capsys):
        """format_command_list should show project_name when available."""
        bindings = [
            HotkeyBinding(
                sequence="cac",
                action="change_directory",
                description="Open Agent Command Center project",
                path="/home/mk/projects/agent_command_center",
                project_name="agent_command_center",
            ),
        ]

        result = format_command_list(bindings)

        assert "cac - agent_command_center - Open Agent Command Center project" in result

    def test_format_command_list_without_project_name(self, capsys):
        """format_command_list should fall back to original format when project_name is None."""
        bindings = [
            HotkeyBinding(
                sequence="tn",
                action="transform_clipboard_name",
                description="Transform clipboard name",
            ),
        ]

        result = format_command_list(bindings)

        assert "tn - Transform clipboard name" in result
        assert " - " not in result.split("tn - ")[1]

    def test_format_command_list_mixed_bindings(self, capsys):
        """format_command_list should handle mix of project_name and non-project bindings."""
        bindings = [
            HotkeyBinding(
                sequence="cac",
                action="change_directory",
                description="Open Agent Command Center project",
                path="/home/mk/projects/agent_command_center",
                project_name="agent_command_center",
            ),
            HotkeyBinding(
                sequence="tn",
                action="transform_clipboard_name",
                description="Transform clipboard name",
            ),
        ]

        result = format_command_list(bindings)

        lines = result.splitlines()
        data_lines = [l for l in lines if l and not l.startswith("=")]
        # cac binding should have project_name
        assert any("cac - agent_command_center -" in l for l in data_lines)
        # tn binding should not have project_name
        assert any("tn - Transform clipboard name" in l for l in data_lines)

    def test_format_command_list_sorts_by_sequence(self, capsys):
        """format_command_list should sort uncategorized bindings by sequence."""
        bindings = [
            HotkeyBinding(
                sequence="z",
                action="type_command",
                description="Zulu action",
                project_name="z_project",
            ),
            HotkeyBinding(
                sequence="a",
                action="type_command",
                description="Alpha action",
                project_name="a_project",
            ),
        ]

        result = format_command_list(bindings)

        lines = result.splitlines()
        data_lines = [l for l in lines if l and not l.startswith("=") and not l.startswith("Available")]
        assert data_lines[0].startswith("a - ")
        assert data_lines[1].startswith("z - ")

    def test_named_groups_print_before_uncategorized_in_config_order(self, capsys):
        """Named groups keep config order and print before UNCATEGORIZED."""
        bindings = [
            HotkeyBinding(
                sequence="zz",
                action="transform_clipboard_name",
                description="Uncategorized action",
            ),
            HotkeyBinding(
                sequence="cif",
                action="change_directory",
                description="Open functions project",
                path="/p/linux_installation_scripts_functions",
                project_name="linux_installation_scripts_functions",
                group="LINUX_INSTALLATION_SCRIPTS",
            ),
            HotkeyBinding(
                sequence="cpa",
                action="change_directory",
                description="Open Phrase Automation project",
                path="/p/phrase_automation",
                project_name="phrase_automation",
                group="LINUX_INSTALLATION_SCRIPTS",
            ),
        ]

        result = format_command_list(bindings)
        lines = result.splitlines()

        inst_idx = lines.index("=== LINUX_INSTALLATION_SCRIPTS ===")
        uncat_idx = lines.index("=== UNCATEGORIZED ===")
        assert inst_idx < uncat_idx
        # Group members preserve their configuration order (cif before cpa).
        cif_idx = next(i for i, l in enumerate(lines) if l.startswith("cif - "))
        cpa_idx = next(i for i, l in enumerate(lines) if l.startswith("cpa - "))
        assert inst_idx < cif_idx < cpa_idx < uncat_idx
        # Ungrouped binding lands in the bottom group.
        zz_idx = next(i for i, l in enumerate(lines) if l.startswith("zz - "))
        assert zz_idx > uncat_idx

    def test_binding_without_group_is_uncategorized(self, capsys):
        """A binding without a group field is shown under UNCATEGORIZED."""
        bindings = [
            HotkeyBinding(
                sequence="cac",
                action="change_directory",
                description="Open Agent Command Center project",
                path="/p/agent_command_center",
                project_name="agent_command_center",
            ),
        ]

        result = format_command_list(bindings)

        assert "=== UNCATEGORIZED ===" in result
        assert "=== LINUX_INSTALLATION_SCRIPTS ===" not in result

    def test_format_command_list_empty_bindings(self, capsys):
        """format_command_list should handle empty bindings gracefully."""
        result = format_command_list([])

        assert "(no commands configured)" in result