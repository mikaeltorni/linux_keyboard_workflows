"""Public behavior of the native ``pa mark-in-progress-done`` command."""

import json
import re
import sys

import pytest

from src.cli import CLIArgumentsParser, handle_mark_in_progress_done
from src.notes.notes_store import NotesStore
from tests.native_tools import run_pa
from tests.notes_documents import CURRENT_VERSION, document_for, note_for
from tests.test_native_reports import Repositories, isolated  # noqa: F401

COMMAND = "mark-in-progress-done"
STAMP = re.compile(rb'"schedule_started_at": "\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}\+00:00"')


def write(path, version=CURRENT_VERSION):
    """Store a finished note, a sibling and notes that wait for either one.

    Parameters: path - notes document; version - schema version.
    Returns: the stored document.
    """
    print(f"path={path} version={version}", file=sys.stderr)
    document = document_for(version)
    document["in_progress_notes"] = [note_for(version, "a"), note_for(version, "b")]
    document["done_notes"] = [note_for(version, f"done{index}") for index in range(3)]
    if version >= 18:
        document["blocked_notes"] = [
            {**note_for(version, "child"), "blocked_on": "a", "schedule_duration": "01:00:00", "schedule_started_at": None},
            {**note_for(version, "other"), "blocked_on": "b"},
            {**note_for(version, "plain"), "blocked_on": "a"},
        ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    print("<private>", file=sys.stderr)
    return document


def finish(tmp_path, path, *options, note="a", **settings):
    """Finish one note where the Python application is unavailable.

    Parameters: tmp_path - isolated folder; path - notes document; options - extra options;
        note - note id; settings - extra environment.
    Returns: the completed process.
    """
    print(f"tmp_path={tmp_path} path={path} options={options} note={note} settings={settings}", file=sys.stderr)
    result = run_pa(tmp_path, tmp_path / "cache", COMMAND, "--id", note, f"--notes-file={path}", *options, **settings)
    print(result, file=sys.stderr)
    return result


@pytest.mark.parametrize("version", [20, CURRENT_VERSION])
@pytest.mark.parametrize(("kept", "limit"), [(None, 200), ("2", 2), ("0", None), ("-3", None)])
def test_finished_note_matches_the_application(tmp_path, isolated, version, kept, limit):  # noqa: F811
    """The application and the command store the same document and release waiting notes.

    Parameters: tmp_path - isolated folder; isolated - settings file; version - schema version;
        kept - limit option; limit - equal application limit.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} isolated={isolated} version={version} kept={kept} limit={limit}", file=sys.stderr)
    python, native = tmp_path / "python/notes.json", tmp_path / "native/notes.json"
    write(python, version)
    write(native, version)
    NotesStore(python, collection="in_progress_notes").move_by_id("a", "done_notes", target_cap=limit)
    result = finish(tmp_path, native, *([] if kept is None else [f"--done-max-entries={kept}"]))
    assert (result.returncode, result.stdout) == (0, '{"moved": true, "note_id": "a"}\n'), result.stderr
    after = json.loads(native.read_text(encoding="utf-8"))
    assert after["done_notes"][-1]["id"] == "a"
    assert len(after["done_notes"]) == min(4, limit or 4)
    assert [note["id"] for note in after["current_notes"]][-2:] == ["child", "plain"]
    assert [note["id"] for note in after["blocked_notes"]] == ["other"]
    # Only the moment the released timer started may differ.
    assert len(STAMP.findall(native.read_bytes())) == len(STAMP.findall(python.read_bytes())) >= 1
    assert STAMP.sub(b"", native.read_bytes()) == STAMP.sub(b"", python.read_bytes())
    print(None, file=sys.stderr)


@pytest.mark.parametrize("note", ["missing", "", "done0"])
def test_unknown_note_changes_nothing(tmp_path, isolated, note):  # noqa: F811
    """A note that is not in progress answers ``moved: false`` and exits with one.

    Parameters: tmp_path - isolated folder; isolated - settings file; note - absent id.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} isolated={isolated} note={note}", file=sys.stderr)
    path = tmp_path / "notes.json"
    write(path)
    before = path.read_bytes()
    result = finish(tmp_path, path, note=note)
    assert result.returncode == 1
    assert json.loads(result.stdout) == {"moved": False, "note_id": note}
    assert "the note was not moved" in result.stderr
    assert path.read_bytes() == before
    print(None, file=sys.stderr)


def test_unreadable_notes_are_kept(tmp_path, isolated):  # noqa: F811
    """A damaged document is reported and left as it was.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    path = tmp_path / "notes.json"
    path.write_text("{", encoding="utf-8")
    result = finish(tmp_path, path)
    assert (result.returncode, json.loads(result.stdout)["moved"]) == (1, False)
    assert path.read_text(encoding="utf-8") == "{"
    print(None, file=sys.stderr)


def test_finished_note_is_committed_to_the_repository(tmp_path, isolated):  # noqa: F811
    """A change to the application's copy is saved and committed like the application's own.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    folder = tmp_path / "work"
    folder.mkdir()
    repositories = Repositories(folder)
    isolated.write_text(
        f"mode=git\nrepo_dir={repositories.local}\nrepo_slug=owner/notes\nauto_commit=true\n", encoding="utf-8"
    )
    session = tmp_path / "project/.notes-session/notes.json"
    write(session)
    result = finish(tmp_path, session)
    assert result.returncode == 0, result.stderr
    assert (repositories.local / "notes.json").read_bytes() == session.read_bytes()
    subject = repositories.git(repositories.local, "log", "-1", "--pretty=%s").strip()
    assert subject == "Move note between collections"
    print(None, file=sys.stderr)


def test_python_hands_the_note_only_form_to_the_native_command(monkeypatch):
    """Shortened options reach the native program in full, so it never hands them back.

    Parameters: monkeypatch - program and argument override.
    Returns: None.
    """
    print(f"monkeypatch={monkeypatch}", file=sys.stderr)
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, args: calls.append(args))
    monkeypatch.setattr(sys, "argv", ["pa", COMMAND, "--id=-a", "--notes", "n.json", "--done", "1_0"])
    handle_mark_in_progress_done(CLIArgumentsParser().parse())
    assert calls == [["pa", COMMAND, "--id=-a", "--notes-file=n.json", "--done-max-entries=10"]]
    print(None, file=sys.stderr)
