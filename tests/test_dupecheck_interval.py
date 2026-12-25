"""Tests for `pa dupecheck_interval` and the Python reader of its settings file."""

import pytest

from src.cli import CLIArgumentsParser, handle_dupecheck_interval
from src.notes.dupecheck_settings import read_dupecheck_interval
from tests.native_tools import run_pa


@pytest.mark.parametrize(("typed", "shown", "clamped"), [
    ("5", "5", False), ("12.3456789", "12.3457", False), ("0.5", "0.5", False), ("600", "600", False),
    ("0", "0.5", True), ("-5", "0.5", True), ("1e9", "600", True), ("inf", "600", True),
])
def test_saved_interval_reaches_the_compose_editor(tmp_path, typed, shown, clamped):
    """A typed wait is limited, saved, shown again and read by the Python editor.

    Parameters: tmp_path - scratch root; typed - argument; shown - printed wait;
        clamped - whether the limits changed it.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} typed={typed} shown={shown} clamped={clamped}")
    settings = tmp_path / "config" / "dupecheck.json"
    result = run_pa(tmp_path, tmp_path / "cache", "dupecheck_interval", typed)
    notice = "clamped to 0.5-600s\n" if clamped else ""
    assert (result.returncode, result.stdout) == (0, f"{shown}\n")
    assert result.stderr == f"{notice}saved to {settings}\n"
    assert run_pa(tmp_path, tmp_path / "cache", "dupecheck_interval").stdout == f"{shown}\n"
    assert f"{read_dupecheck_interval(settings):g}" == shown
    print(None)


@pytest.mark.parametrize("contents", [None, "x", "[1]", '{"interval_seconds": null}'])
def test_unusable_file_shows_the_default(tmp_path, contents):
    """A missing or malformed file means ten seconds and is left alone.

    Parameters: tmp_path - scratch root; contents - settings text or no file.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} contents={contents}")
    settings = tmp_path / "config" / "dupecheck.json"
    if contents is not None:
        settings.parent.mkdir()
        settings.write_text(contents, encoding="utf-8")
    result = run_pa(tmp_path, tmp_path / "cache", "dupecheck_interval")
    assert (result.returncode, result.stdout, result.stderr) == (0, "10\n", "")
    assert settings.exists() is (contents is not None)
    print(None)


def test_python_hands_the_seconds_to_the_native_command(monkeypatch):
    """Number spellings only Python accepts are forwarded in plain form.

    Parameters: monkeypatch - argument override.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}")
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, arguments: calls.append(arguments))
    for words in ([], ["1_0"]):
        monkeypatch.setattr("sys.argv", ["pa", "dupecheck_interval", *words])
        handle_dupecheck_interval(CLIArgumentsParser().parse())
    assert calls == [["pa", "dupecheck_interval"], ["pa", "dupecheck_interval", "10.0"]]
    print(None)
