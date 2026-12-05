"""Tests for ``pa ap`` — notes-commit autopush status and toggle."""

from __future__ import annotations

from subprocess import CompletedProcess
from unittest.mock import MagicMock

import pytest

from src.cli import AP_COMMAND, CLIArgumentsParser, handle_ap
from src.notes.git_sync import (
    NotesGitConfig,
    NotesGitSync,
    notes_git_config_path,
    read_notes_auto_push,
    write_notes_auto_push,
)


def _write_conf(path, *, auto_commit: bool = True, auto_push: bool = False, mode: str = "git"):
    """Write a minimal notes-git.conf for tests (never the live conf)."""
    path.write_text(
        f"mode={mode}\n"
        f"repo_dir=/tmp/fake-notes-repo\n"
        f"repo_slug=owner/notes\n"
        f"auto_commit={'true' if auto_commit else 'false'}\n"
        f"auto_push={'true' if auto_push else 'false'}\n",
        encoding="utf-8",
    )


def test_notes_git_config_path_honors_env(tmp_path, monkeypatch):
    """PHRASE_AUTOMATION_NOTES_GIT_CONFIG selects the conf file."""
    conf = tmp_path / "notes-git.conf"
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))
    assert notes_git_config_path() == conf


def test_read_write_auto_push_roundtrip(tmp_path):
    """Enable and disable persist in the conf and survive a re-read."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=False)

    assert read_notes_auto_push(conf) is False
    assert write_notes_auto_push(True, conf) is True
    assert read_notes_auto_push(conf) is True
    text = conf.read_text(encoding="utf-8")
    assert "auto_push=true" in text
    assert "auto_commit=true" in text  # other keys preserved

    assert write_notes_auto_push(False, conf) is False
    assert read_notes_auto_push(conf) is False
    assert "auto_push=false" in conf.read_text(encoding="utf-8")


def test_write_auto_push_creates_conf_when_missing(tmp_path):
    """A missing conf still accepts an auto_push write (creates the file)."""
    conf = tmp_path / "nested" / "notes-git.conf"
    assert write_notes_auto_push(True, conf) is True
    assert conf.is_file()
    assert read_notes_auto_push(conf) is True


def test_handle_ap_status_prints_disabled(tmp_path, monkeypatch, capsys):
    """Bare ``pa ap`` reports disabled when conf has auto_push=false."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))
    monkeypatch.setattr("sys.argv", ["pa", "ap"])

    args = CLIArgumentsParser(logger=MagicMock()).parse()
    assert args.command == AP_COMMAND
    assert args.mode is None

    handle_ap(args)
    out = capsys.readouterr().out.lower()
    assert "disabled" in out
    assert "autopush" in out or "auto-push" in out or "auto push" in out


def test_handle_ap_status_prints_enabled(tmp_path, monkeypatch, capsys):
    """Bare ``pa ap`` reports enabled when conf has auto_push=true."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=True)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))
    monkeypatch.setattr("sys.argv", ["pa", "ap"])

    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    out = capsys.readouterr().out.lower()
    assert "enabled" in out


def test_handle_ap_enable_then_status(tmp_path, monkeypatch, capsys):
    """``pa ap on`` flips the conf and a later status query shows enabled."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))

    monkeypatch.setattr("sys.argv", ["pa", "ap", "on"])
    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    first = capsys.readouterr().out.lower()
    assert "enabled" in first
    assert read_notes_auto_push(conf) is True

    monkeypatch.setattr("sys.argv", ["pa", "ap"])
    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    assert "enabled" in capsys.readouterr().out.lower()


def test_handle_ap_disable_then_status(tmp_path, monkeypatch, capsys):
    """``pa ap off`` flips the conf and a later status query shows disabled."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=True)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))

    monkeypatch.setattr("sys.argv", ["pa", "ap", "off"])
    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    assert "disabled" in capsys.readouterr().out.lower()
    assert read_notes_auto_push(conf) is False

    monkeypatch.setattr("sys.argv", ["pa", "ap"])
    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    assert "disabled" in capsys.readouterr().out.lower()


@pytest.mark.parametrize(
    "token",
    ["on", "off", "enable", "disable", "true", "false", "1", "0", "ON", "OFF"],
)
def test_handle_ap_accepts_common_mode_tokens(tmp_path, monkeypatch, capsys, token):
    """Enable/disable accept the usual on/off synonyms (case-insensitive)."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))
    monkeypatch.setattr("sys.argv", ["pa", "ap", token])

    handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    out = capsys.readouterr().out.lower()
    want_enabled = token.lower() in {"on", "enable", "true", "1"}
    assert ("enabled" in out) is want_enabled
    assert ("disabled" in out) is (not want_enabled)
    assert read_notes_auto_push(conf) is want_enabled


def test_handle_ap_rejects_unknown_mode(tmp_path, monkeypatch):
    """Unknown mode tokens exit non-zero with a clear error."""
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=False)
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))
    monkeypatch.setattr("sys.argv", ["pa", "ap", "maybe"])

    args = CLIArgumentsParser(logger=MagicMock()).parse()
    with pytest.raises(SystemExit) as exc:
        handle_ap(args)
    assert exc.value.code != 0


def test_pa_help_lists_ap_subcommand(monkeypatch, capsys):
    """``pa --help`` advertises the ``ap`` subcommand and mentions autopush."""
    monkeypatch.setattr("sys.argv", ["pa", "--help"])
    with pytest.raises(SystemExit) as exc:
        CLIArgumentsParser(logger=MagicMock()).parse()
    assert exc.value.code == 0
    help_text = capsys.readouterr().out.lower()
    assert " ap" in help_text or "{ap" in help_text or "\nap" in help_text or "  ap" in help_text
    # Subparser help is nested; also check ap --help for the description.
    monkeypatch.setattr("sys.argv", ["pa", "ap", "--help"])
    with pytest.raises(SystemExit) as exc2:
        CLIArgumentsParser(logger=MagicMock()).parse()
    assert exc2.value.code == 0
    ap_help = capsys.readouterr().out.lower()
    assert "ap" in ap_help
    assert "autopush" in ap_help or "auto-push" in ap_help or "auto push" in ap_help


def test_ap_is_registered_as_machine_command():
    """``ap`` is part of the machine-command set so app.py dispatches it cleanly."""
    import inspect

    import src.app as app_mod
    from src.app import main
    from src.cli import AP_COMMAND as cli_ap

    assert cli_ap == "ap"
    source = inspect.getsource(main)
    assert "AP_COMMAND" in source
    assert "handle_ap" in source
    assert "AP_COMMAND" in inspect.getsource(app_mod)


def test_sync_re_reads_auto_push_from_conf(tmp_path, monkeypatch):
    """After ``pa ap`` flips conf, the next commit push decision follows it.

    Uses a real NotesGitSync with a config_path so live re-read is exercised,
    not a hand-rolled should_push helper.
    """
    conf = tmp_path / "notes-git.conf"
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    conf.write_text(
        f"mode=git\nrepo_dir={repo}\nrepo_slug=owner/notes\n"
        "auto_commit=true\nauto_push=false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PHRASE_AUTOMATION_NOTES_GIT_CONFIG", str(conf))

    config = NotesGitConfig.load(conf)
    assert config.auto_push is False
    assert config.config_path == conf

    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(list(command))
        if command[:3] == ["gh", "repo", "view"]:
            return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")
        if command[:4] == ["git", "diff", "--cached", "--quiet"]:
            return CompletedProcess(command, 1, stdout="", stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(config, runner=run)

    # Conf still false → no push
    assert sync.record_change("first") is True
    assert not any(c[:2] == ["git", "push"] for c in calls)

    # Live flip without rebuilding NotesGitSync
    write_notes_auto_push(True, conf)
    calls.clear()
    assert sync.record_change("second") is True
    assert any(c[:2] == ["git", "push"] for c in calls)

    write_notes_auto_push(False, conf)
    calls.clear()
    assert sync.record_change("third") is True
    assert not any(c[:2] == ["git", "push"] for c in calls)
