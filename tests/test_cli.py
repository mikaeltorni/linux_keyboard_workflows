"""Tests for src/cli.py — argument parsing and command handlers."""

import json
import tomllib
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from src.cli import (
    HELP_COMMAND,
    NOTE_ADD_COMMAND,
    NOTE_UPDATE_COMMAND,
    CLIArgumentsParser,
    handle_help,
    handle_add_in_progress_note,
    handle_mark_in_progress_done,
    handle_mark_in_progress_transferred,
    handle_note_update,
    handle_print_commands,
)
from src.hotkey_binding import HotkeyBinding
from src.notes.notes_store import NotesStore


def test_project_exposes_pa_console_command():
    """The installed package should expose ``pa`` as a console command."""
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))

    assert project["project"]["scripts"]["pa"] == "src.app:main"
    assert project["tool"]["setuptools"]["packages"]["find"]["include"] == ["src*"]


def test_installer_installs_pa_as_a_uv_tool():
    """A clean installation should place ``pa`` in the target user's PATH."""
    installer = Path("install.sh").read_text(encoding="utf-8")

    assert 'tool install --force --editable "$PROJECT_DIR"' in installer
    assert 'command -v pa' in installer


class TestCLIArgumentsParser:
    """Test suite for CLIArgumentsParser."""

    def test_init_creates_parser(self):
        """__init__ should create an argparse parser."""
        mock_logger = MagicMock()
        parser = CLIArgumentsParser(logger=mock_logger)
        assert parser._parser is not None

    def test_build_parser_returns_argumentparser(self):
        """_build_parser should return an ArgumentParser instance."""
        mock_logger = MagicMock()
        parser = CLIArgumentsParser(logger=mock_logger)

        result = parser._build_parser()
        assert hasattr(result, 'parse_args')

    def test_parse_calls_parser_parse_args(self):
        """parse() should delegate to the underlying argparse parser."""
        from unittest.mock import patch

        mock_logger = MagicMock()
        parser = CLIArgumentsParser(logger=mock_logger)

        with patch.object(parser._parser, 'parse_args', return_value=MagicMock()) as mock_parse:
            result = parser.parse()
            mock_parse.assert_called_once()
            assert result is not None

    def test_parse_returns_namespace(self):
        """parse() should return an argparse.Namespace object."""
        from unittest.mock import patch

        mock_logger = MagicMock()
        parser = CLIArgumentsParser(logger=mock_logger)

        expected_ns = MagicMock()
        with patch.object(parser._parser, 'parse_args', return_value=expected_ns):
            result = parser.parse()
            assert result is expected_ns

    def test_parse_with_ls_command(self, monkeypatch):
        """parse() should return 'ls' in command when 'pa ls' is called."""
        monkeypatch.setattr('sys.argv', ['pa', 'ls'])
        mock_logger = MagicMock()
        parser = CLIArgumentsParser(logger=mock_logger)

        result = parser.parse()
        assert result.command == "ls"

    def test_add_in_progress_parses_nontrivial_arguments(self, monkeypatch):
        """The bridge accepts a multi-word prompt and all launch metadata."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                "add-in-progress",
                "--text",
                "preserve every word here",
                "--harness",
                "oa",
                "--project-path",
                "/repo/project",
                "--model",
                "model-id",
                "--effort",
                "xhigh",
            ],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()
        assert args.command == "add-in-progress"
        assert args.text == "preserve every word here"
        assert args.harness == "oa"
        assert args.project_path == "/repo/project"
        assert args.model == "model-id"
        assert args.effort == "xhigh"

    def test_note_add_parses_machine_safe_task_metadata(self, monkeypatch):
        """Agents can add a multi-word project-tagged task without a GUI."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                NOTE_ADD_COMMAND,
                "--text",
                "Finish the thesis repository",
                "--project",
                "/repo/thesis",
                "--deadline",
                "2026-08-29T18:00:00+03:00",
                "--notes-file",
                "/tmp/notes.json",
            ],
        )

        args = CLIArgumentsParser(logger=MagicMock()).parse()

        assert args.command == NOTE_ADD_COMMAND
        assert args.text == "Finish the thesis repository"
        assert args.project == "/repo/thesis"
        assert args.deadline == "2026-08-29T18:00:00+03:00"
        assert args.notes_file == "/tmp/notes.json"

    def test_note_update_parses_natural_schedule_and_skill(self, monkeypatch):
        """Agents can edit one stable note using a human date phrase."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                NOTE_UPDATE_COMMAND,
                "--id",
                "note-123",
                "--text",
                "Finish it off",
                "--deadline",
                "next monday 17:30",
                "--project",
                "Thesis",
                "--skill",
                "github-seo",
            ],
        )

        args = CLIArgumentsParser(logger=MagicMock()).parse()

        assert args.command == NOTE_UPDATE_COMMAND
        assert args.note_id == "note-123"
        assert args.deadline == "next monday 17:30"
        assert args.project == "Thesis"
        assert args.skills == ["github-seo"]
        assert args.notify is False
        assert args.clear_notify is False

    def test_note_update_parses_notify_enable_flag(self, monkeypatch):
        """Agents can enable the deadline bell on the same update path."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                NOTE_UPDATE_COMMAND,
                "--id",
                "note-123",
                "--deadline",
                "2026-09-09T23:59:00+03:00",
                "--notify",
            ],
        )

        args = CLIArgumentsParser(logger=MagicMock()).parse()

        assert args.command == NOTE_UPDATE_COMMAND
        assert args.note_id == "note-123"
        assert args.deadline == "2026-09-09T23:59:00+03:00"
        assert args.notify is True
        assert args.clear_notify is False

    def test_note_update_help_exposes_notify_option(self):
        """``pa note-update --help`` advertises the bell enable flag."""
        parser = CLIArgumentsParser(logger=MagicMock())
        help_text = parser._subcommands[NOTE_UPDATE_COMMAND].format_help()

        assert "--notify" in help_text
        assert "--clear-notify" in help_text


class TestHandleNoteUpdate:
    """CLI handler for the additive one-note update surface."""

    def test_handle_note_update_enables_notify_on_tmp_notes(self, tmp_path, capsys, monkeypatch):
        """The shipped handler can turn the bell on without moving the note."""
        notes_file = tmp_path / "notes.json"
        store = NotesStore(notes_file)
        store.add(
            "keep this wording",
            deadline="2026-09-02T23:59:00+03:00",
            notify=False,
        )
        note_id = store.read_entries_sorted()[0].id
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                NOTE_UPDATE_COMMAND,
                "--id",
                note_id,
                "--notify",
                "--notes-file",
                str(notes_file),
            ],
        )

        handle_note_update(CLIArgumentsParser(logger=MagicMock()).parse())

        payload = json.loads(capsys.readouterr().out)
        entry = NotesStore(notes_file).read_entries_sorted()[0]
        assert payload["status"] == "updated"
        assert payload["note"]["id"] == note_id
        assert payload["note"]["notify"] is True
        assert payload["note"]["text"] == "keep this wording"
        assert entry.id == note_id
        assert entry.notify is True
        assert entry.text == "keep this wording"
        assert NotesStore(notes_file).read_newest_first() == ["keep this wording"]

    def test_mark_in_progress_done_parses_required_linkage(self, monkeypatch):
        """The completion bridge requires both the note id and exact file path."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                "mark-in-progress-done",
                "--id",
                "note-1",
                "--notes-file",
                "/repo/notes.json",
            ],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()
        assert args.command == "mark-in-progress-done"
        assert args.note_id == "note-1"
        assert args.notes_file == "/repo/notes.json"

    def test_mark_in_progress_transferred_parses_receiver_linkage(self, monkeypatch):
        """The transfer bridge accepts exact note and receiver metadata."""
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                "mark-in-progress-transferred",
                "--id",
                "note-1",
                "--notes-file",
                "/repo/notes.json",
                "--harness",
                "ca",
                "--model",
                "gpt-6-astra",
                "--effort",
                "high",
                "--codex-instance",
                "2",
                "--worktree",
                "/repo/.worktrees/repo/repo_fix-forecast",
            ],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()
        assert args.command == "mark-in-progress-transferred"
        assert args.note_id == "note-1"
        assert args.notes_file == "/repo/notes.json"
        assert args.harness == "ca"
        assert args.model == "gpt-6-astra"
        assert args.effort == "high"
        assert args.codex_instance == 2
        assert args.worktree == "/repo/.worktrees/repo/repo_fix-forecast"


class TestHandlePrintCommands:
    """Test suite for handle_print_commands function."""

    def test_handle_print_commands_prints_bindings(self, capsys):
        """handle_print_commands should print all bindings to console."""
        bindings = [
            HotkeyBinding(sequence="cac", action="change_directory",
                          description="Agent Command Center", path="/home/mk/projects/agent_command_center"),
            HotkeyBinding(sequence="tn", action="transform_clipboard_name",
                          description="Transform clipboard name"),
        ]

        handle_print_commands(bindings)

        captured = capsys.readouterr()
        assert "Available Phrase Automation Commands" in captured.out
        assert "cac - Agent Command Center" in captured.out
        assert "tn - Transform clipboard name" in captured.out

    def test_handle_print_commands_sorts_by_sequence(self, capsys):
        """Commands should print alphabetically by shortcut sequence."""
        bindings = [
            HotkeyBinding(sequence="z", action="type_command", description="Alpha action"),
            HotkeyBinding(sequence="a", action="type_command", description="Zulu action"),
        ]

        handle_print_commands(bindings)

        lines = capsys.readouterr().out.splitlines()
        data_lines = [line for line in lines[2:] if line and not line.startswith("===")]
        assert data_lines == ["a - Zulu action", "z - Alpha action"]

    def test_handle_print_commands_handles_empty_bindings(self, capsys):
        """handle_print_commands should handle empty bindings gracefully."""
        handle_print_commands([])

        captured = capsys.readouterr()
        assert "Available Phrase Automation Commands" in captured.out
        assert "(no commands configured)" in captured.out


class TestInProgressCLIHandlers:
    """Bridge handlers keep stdout machine-readable for launcher subprocesses."""

    def test_add_handler_emits_one_json_line(self, tmp_path, monkeypatch, capsys):
        """A successful add returns linkage JSON and no logger diagnostics."""
        notes_file = tmp_path / "notes.json"
        monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_FILE", str(notes_file))
        monkeypatch.setattr(
            "sys.argv",
            ["pa", "add-in-progress", "--text", "launch this idea", "--harness", "ca"],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()

        handle_add_in_progress_note(args, logger=MagicMock())

        lines = capsys.readouterr().out.splitlines()
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["note_id"]
        assert payload["notes_file"] == str(notes_file)

    def test_mark_handler_emits_success_json(self, tmp_path, monkeypatch, capsys):
        """A linked note can be completed through the machine-readable CLI."""
        notes_file = tmp_path / "notes.json"
        store = NotesStore(path=notes_file, collection="in_progress_notes")
        store.add("done me", note_id="note-1")
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                "mark-in-progress-done",
                "--id",
                "note-1",
                "--notes-file",
                str(notes_file),
            ],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()

        handle_mark_in_progress_done(args, logger=MagicMock())

        assert json.loads(capsys.readouterr().out) == {"moved": True, "note_id": "note-1"}

    def test_transfer_handler_retargets_only_linked_note(
        self, tmp_path, monkeypatch, capsys
    ):
        """The ACC bridge atomically moves note ownership to the receiver."""
        notes_file = tmp_path / "notes.json"
        store = NotesStore(path=notes_file, collection="in_progress_notes")
        store.add(
            "transferred",
            note_id="note-1",
            agent_harness="cca",
            agent_model="opus",
            agent_effort="medium",
        )
        store.set_agent_worktree_at(0, "/repo/.worktrees/repo/repo_old")
        store.add(
            "untouched",
            note_id="note-2",
            agent_harness="cca",
            agent_model="sonnet",
            agent_effort="high",
        )
        capsys.readouterr()
        monkeypatch.setattr(
            "sys.argv",
            [
                "pa",
                "mark-in-progress-transferred",
                "--id",
                "note-1",
                "--notes-file",
                str(notes_file),
                "--harness",
                "ca",
                "--model",
                "gpt-6-astra",
                "--effort",
                "high",
                "--codex-instance",
                "1",
                "--worktree",
                "/repo/.worktrees/repo/repo_fix-forecast",
            ],
        )
        args = CLIArgumentsParser(logger=MagicMock()).parse()

        handle_mark_in_progress_transferred(args, logger=MagicMock())

        assert json.loads(capsys.readouterr().out) == {
            "marked": True,
            "note_id": "note-1",
        }
        by_id = {entry.id: entry for entry in store.read_entries_sorted()}
        assert by_id["note-1"].system_tags == ["context-transfer"]
        assert by_id["note-1"].agent_transferred is True
        assert by_id["note-1"].agent_harness == "ca"
        assert by_id["note-1"].agent_model == "gpt-6-astra"
        assert by_id["note-1"].agent_effort == "high"
        assert by_id["note-1"].agent_codex_instance == 1
        assert by_id["note-1"].agent_worktree == (
            "/repo/.worktrees/repo/repo_fix-forecast"
        )
        assert by_id["note-2"].system_tags == []
        assert by_id["note-2"].agent_harness == "cca"
        assert by_id["note-2"].agent_model == "sonnet"


class TestHelpCommand:
    """``pa help`` prints the command surface without starting the service."""

    def test_help_command_parses_with_optional_topic(self, monkeypatch):
        """``pa help env`` should parse into the help command with a topic."""
        monkeypatch.setattr("sys.argv", ["pa", "help", "env"])

        args = CLIArgumentsParser(logger=MagicMock()).parse()

        assert args.command == HELP_COMMAND
        assert args.topic == "env"

    def test_bare_help_lists_every_command(self, monkeypatch, capsys):
        """``pa help`` should print usage naming each registered subcommand."""
        monkeypatch.setattr("sys.argv", ["pa", "help"])
        parser = CLIArgumentsParser(logger=MagicMock())
        args = parser.parse()

        handle_help(args, parser, logger=MagicMock())

        output = capsys.readouterr().out
        assert "usage: pa" in output
        for name in ("ls", "env", "find-duplicates", "ap", "add-project"):
            assert name in output

    def test_help_topic_prints_that_commands_options(self, monkeypatch, capsys):
        """``pa help env`` should print the env subcommand's own usage."""
        monkeypatch.setattr("sys.argv", ["pa", "help", "env"])
        parser = CLIArgumentsParser(logger=MagicMock())
        args = parser.parse()

        handle_help(args, parser, logger=MagicMock())

        output = capsys.readouterr().out
        assert "usage: pa env" in output
        assert "--json" in output

    def test_help_topic_accepts_an_alias(self, monkeypatch, capsys):
        """Aliases such as ``fd`` are documented topics too."""
        monkeypatch.setattr("sys.argv", ["pa", "help", "fd"])
        parser = CLIArgumentsParser(logger=MagicMock())
        args = parser.parse()

        handle_help(args, parser, logger=MagicMock())

        assert "--threshold" in capsys.readouterr().out

    def test_unknown_topic_exits_two_and_lists_commands(self, monkeypatch, capsys):
        """An unknown topic fails loudly on stderr instead of printing usage."""
        monkeypatch.setattr("sys.argv", ["pa", "help", "nope"])
        parser = CLIArgumentsParser(logger=MagicMock())
        args = parser.parse()

        with pytest.raises(SystemExit) as excinfo:
            handle_help(args, parser, logger=MagicMock())

        assert excinfo.value.code == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "unknown command 'nope'" in captured.err
        assert "env" in captured.err

    def test_help_is_a_machine_command(self):
        """``pa help`` must not build hotkey settings or log to the console."""
        source = Path("src/app.py").read_text(encoding="utf-8")
        machine_commands = source.split("machine_command = ")[1].split("}")[0]

        assert "HELP_COMMAND" in machine_commands

    def test_command_names_cover_every_subparser(self):
        """command_names() should expose the same names argparse accepts."""
        parser = CLIArgumentsParser(logger=MagicMock())

        names = parser.command_names()

        assert names[0] == HELP_COMMAND
        assert {"ls", "env", "fd", "find-duplicates"} <= set(names)
