"""Tests for the ``pa find-duplicates`` command."""

import json
import sys

import pytest

from src.cli import FIND_DUPLICATES_NAMES, CLIArgumentsParser, handle_find_duplicates
from src.notes.notes_store import NotesStore
from tests.native_tools import run_pa


def _seed_notes(folder, texts):
    """Write notes through the application's own store.

    Parameters: folder - isolated folder; texts - note texts.
    Returns: the notes file.
    """
    print(f"folder={folder} texts={texts}", file=sys.stderr)
    path = folder / "notes.json"
    store = NotesStore(path=path, collection="current_notes")
    for text in texts:
        store.add(text)
    print(path, file=sys.stderr)
    return path


def _groups(result):
    """Read the reported groups as text and score pairs.

    Parameters: result - finished command.
    Returns: one list of pairs per group.
    """
    print(f"result={result}", file=sys.stderr)
    clusters = json.loads(result.stdout)["clusters"]
    groups = [[(note["text"], note["score"]) for note in item["notes"]] for item in clusters]
    print(groups, file=sys.stderr)
    return groups


@pytest.mark.parametrize("command", sorted(FIND_DUPLICATES_NAMES))
def test_groups_follow_chains_and_put_the_largest_first(tmp_path, command):
    """Linked notes share a group even when its ends are not alike.

    Parameters: tmp_path - isolated folder; command - command spelling.
    Returns: None
    """
    print(f"tmp_path={tmp_path} command={command}", file=sys.stderr)
    path = _seed_notes(tmp_path, ["abcdefgh", "milk", "abcdefxy", "Milk", "abcdwvxy", "alone"])
    before = path.read_bytes()
    result = run_pa(tmp_path, tmp_path / "cache", command, "--json", "--threshold=0.7", f"--notes-file={path}")
    assert result.returncode == 0, result.stderr
    groups = _groups(result)
    assert [len(group) for group in groups] == [3, 2]
    assert {text for text, _ in groups[0]} == {"abcdefgh", "abcdefxy", "abcdwvxy"}
    assert [score for _, score in groups[1]] == [1.0, 1.0]
    member = json.loads(result.stdout)["clusters"][0]["notes"][0]
    assert set(member) == {"id", "text", "collection", "score"}
    assert path.read_bytes() == before
    print(None, file=sys.stderr)


def test_text_report_and_threshold(tmp_path):
    """The readable report names the score, or says nothing matched.

    Parameters: tmp_path - isolated folder.
    Returns: None
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    path = _seed_notes(tmp_path, ["Renew my passport before the trip", "renew passport before trip"])
    found = run_pa(tmp_path, tmp_path / "cache", "fd", "--notes-file", str(path))
    assert "Found 1 near-duplicate group(s)" in found.stdout
    assert "renew passport before trip" in found.stdout
    strict = run_pa(tmp_path, tmp_path / "cache", "fd", "--threshold", "0.999", "--notes-file", str(path))
    assert "No near-duplicate notes found" in strict.stdout
    print(None, file=sys.stderr)


@pytest.mark.parametrize("threshold", ["1.5", "-0.1", "nan"])
def test_threshold_outside_the_range_is_rejected(tmp_path, threshold):
    """An impossible similarity is an error.

    Parameters: tmp_path - isolated folder; threshold - rejected value.
    Returns: None
    """
    print(f"tmp_path={tmp_path} threshold={threshold}", file=sys.stderr)
    path = _seed_notes(tmp_path, [])
    result = run_pa(tmp_path, tmp_path / "cache", "fd", f"--threshold={threshold}", f"--notes-file={path}")
    assert result.returncode == 1
    assert "--threshold must be between 0.0 and 1.0" in result.stderr
    print(None, file=sys.stderr)


@pytest.mark.parametrize("spelling, expected", [
    ([], ["--threshold=0.82"]),
    (["--thresh", "1_0", "--js"], ["--threshold=10.0", "--json"]),
    (["--notes", "a b.json"], ["--threshold=0.82", "--notes-file=a b.json"]),
])
def test_python_hands_parsed_options_to_the_native_command(monkeypatch, spelling, expected):
    """Shortened options reach the native program in full, so it never hands them back.

    Parameters: monkeypatch - program and argument override; spelling - typed options;
        expected - forwarded options.
    Returns: None
    """
    print(f"monkeypatch={monkeypatch} spelling={spelling} expected={expected}", file=sys.stderr)
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, arguments: calls.append(arguments))
    monkeypatch.setattr(sys, "argv", ["pa", "fd", *spelling])
    handle_find_duplicates(CLIArgumentsParser().parse())
    assert calls == [["pa", "find-duplicates", *expected]]
    print(None, file=sys.stderr)


def test_unreadable_file_name_is_rejected(monkeypatch):
    """A name the native program cannot read ends with an error, not a loop.

    Parameters: monkeypatch - argument override.
    Returns: None
    """
    print(f"monkeypatch={monkeypatch}", file=sys.stderr)
    monkeypatch.setattr(sys, "argv", ["pa", "fd", "--notes-file", "bad\udcff.json"])
    with pytest.raises(SystemExit, match="valid UTF-8"):
        handle_find_duplicates(CLIArgumentsParser().parse())
    print(None, file=sys.stderr)
