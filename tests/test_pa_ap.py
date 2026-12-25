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
)
from tests.native_tools import run_pa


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
    """KBW_NOTES_GIT_CONFIG selects the conf file."""
    conf = tmp_path / "notes-git.conf"
    monkeypatch.setenv("KBW_NOTES_GIT_CONFIG", str(conf))
    assert notes_git_config_path() == conf


def _pa(tmp_path, conf, *arguments):
    """Run the native command against one settings file.

    Parameters: tmp_path - isolated cache; conf - settings file; arguments - command words.
    Returns: the finished command.
    """
    print(f"tmp_path={tmp_path} conf={conf} arguments={arguments}")
    result = run_pa(tmp_path, tmp_path / "cache", *arguments, KBW_NOTES_GIT_CONFIG=str(conf))
    print(result)
    return result


@pytest.mark.parametrize(("token", "enabled"), [
    ("on", True), ("off", False), ("enable", True), ("disable", False), ("true", True),
    ("false", False), ("1", True), ("0", False), ("ON", True), ("OFF", False), ("yes", True), ("no", False),
])
def test_setting_is_saved_and_reported(tmp_path, token, enabled):
    """Every spelling flips the setting, keeps the other lines and shows in the status.

    Parameters: tmp_path - scratch root; token - typed word; enabled - expected setting.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} token={token} enabled={enabled}")
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=not enabled)
    before = conf.read_text(encoding="utf-8")
    status = f"Notes commit autopush is {'enabled' if enabled else 'disabled'}\n"
    opposite = f"Notes commit autopush is {'disabled' if enabled else 'enabled'}\n"
    assert _pa(tmp_path, conf, "ap").stdout == opposite
    result = _pa(tmp_path, conf, "ap", token)
    assert (result.returncode, result.stdout, result.stderr) == (0, status, f"saved to {conf}\n")
    old, new = (f"auto_push={str(value).lower()}" for value in (not enabled, enabled))
    assert conf.read_text(encoding="utf-8") == before.replace(old, new)
    assert _pa(tmp_path, conf, "ap").stdout == status
    print(None)


def test_missing_settings_file_is_created(tmp_path):
    """The status of a missing file is disabled, and enabling creates it.

    Parameters: tmp_path - scratch root.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}")
    conf = tmp_path / "nested" / "notes-git.conf"
    assert _pa(tmp_path, conf, "ap").stdout == "Notes commit autopush is disabled\n"
    assert not conf.exists()
    assert _pa(tmp_path, conf, "ap", "on").returncode == 0
    assert conf.read_text(encoding="utf-8") == "auto_push=true\n"
    print(None)


@pytest.mark.parametrize("words", [("maybe",), ("",), ("--", "-x")])
def test_unknown_mode_changes_nothing(tmp_path, words):
    """Unknown words exit with the usage line and leave the file alone.

    Parameters: tmp_path - scratch root; words - rejected arguments.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} words={words}")
    conf = tmp_path / "notes-git.conf"
    _write_conf(conf, auto_push=True)
    before = conf.read_bytes()
    result = _pa(tmp_path, conf, "ap", *words)
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("usage: pa ap [on|off")
    assert conf.read_bytes() == before
    print(None)


def test_python_hands_the_mode_to_the_native_command(monkeypatch):
    """The Python parser forwards a parsed mode, even one that looks like an option.

    Parameters: monkeypatch - argument override.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, arguments: calls.append(arguments))
    for words in ([], ["on"], ["--", "-x"]):
        monkeypatch.setattr("sys.argv", ["pa", "ap", *words])
        handle_ap(CLIArgumentsParser(logger=MagicMock()).parse())
    assert calls == [["pa", "ap"], ["pa", "ap", "--", "on"], ["pa", "ap", "--", "-x"]]
    print(None)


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
    monkeypatch.setenv("KBW_NOTES_GIT_CONFIG", str(conf))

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
    _pa(tmp_path, conf, "ap", "on")
    calls.clear()
    assert sync.record_change("second") is True
    assert any(c[:2] == ["git", "push"] for c in calls)

    _pa(tmp_path, conf, "ap", "off")
    calls.clear()
    assert sync.record_change("third") is True
    assert not any(c[:2] == ["git", "push"] for c in calls)
