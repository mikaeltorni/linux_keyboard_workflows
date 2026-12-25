"""Public behavior of the native ``pa note-add`` and ``pa note-update`` commands."""

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from src.cli import CLIArgumentsParser, handle_note_add, handle_note_update
from src.notes.notes_store import NotesStore
from src.notes.tool_cli import resolve_deadline
from tests.native_tools import run_pa
from tests.notes_documents import CURRENT_VERSION, document_for, note_for
from tests.test_native_reports import Repositories, isolated  # noqa: F401

DEADLINE = "2030-01-02T09:30+02:00"


@pytest.fixture
def notes(tmp_path):
    """Store two different open notes and one finished note.

    Parameters: tmp_path - isolated folder.
    Returns: path of the notes.
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    document = document_for(CURRENT_VERSION)
    document["current_notes"] = [note_for(CURRENT_VERSION, "open", text="Repair the login page")]
    document["blocked_notes"] = [note_for(CURRENT_VERSION, "waiting", text="Water the garden")]
    document["done_notes"] = [note_for(CURRENT_VERSION, "finished", text="Repair the login form")]
    result = tmp_path / "notes.json"
    result.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    print(result, file=sys.stderr)
    return result


def edit(path, command, *options, **settings):
    """Run one command where the Python application is unavailable.

    Parameters: path - notes file; command - its name; options - its options;
        settings - extra environment.
    Returns: the completed process.
    """
    print(f"path={path} command={command} options={options} settings={settings}", file=sys.stderr)
    result = run_pa(path.parent, path.parent / "cache", command, f"--notes-file={path}", *options, **settings)
    print(result, file=sys.stderr)
    return result


def test_added_note_keeps_everything_else(notes):
    """A note is added once, after a private backup, and similar notes are shown.

    Parameters: notes - stored notes.
    Returns: None.
    """
    print(f"notes={notes}", file=sys.stderr)
    before = notes.read_bytes()
    options = ("--text", " Repair  the login\tpage ☕ ", "--project", "P1", "--priority", "low")
    skills = ("--skill", " seo ", "--skill", "seo", "--skill=docs")
    result = edit(notes, "note-add", *options, *skills, f"--deadline={DEADLINE}")
    assert result.returncode == 1 and "unknown notes project: P1" in result.stderr
    assert notes.read_bytes() == before
    options = (*options[:3], "p1", *options[4:])
    result = edit(notes, "note-add", *options, *skills, f"--deadline={DEADLINE}")
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    backup = Path(answer["backup_file"])
    assert backup.read_bytes() == before
    assert re.fullmatch(r"notes-\d{8}T\d{6}\.\d{6}Z\.json", backup.name)
    assert (backup.stat().st_mode & 0o777, backup.parent.stat().st_mode & 0o777) == (0o600, 0o700)
    assert answer["status"] == "added"
    assert answer["note"] == {
        "id": answer["note"]["id"],
        "text": "Repair the login page ☕",
        "project": "p1",
        "deadline": DEADLINE,
        "priority": "low",
        "dispatch_skills": ["seo", "docs"],
    }
    assert [match["note_id"] for match in answer["similar_notes"]][0] == "open"
    assert "finished" not in [match["note_id"] for match in answer["similar_notes"]]
    assert "Closest existing notes:\n" in result.stderr
    old, new = json.loads(before), json.loads(notes.read_text(encoding="utf-8"))
    added = new["current_notes"].pop()
    assert (new, added["id"]) == (old, answer["note"]["id"])
    entry = next(e for e in NotesStore(notes).read_entries_sorted() if e.id == added["id"])
    assert (entry.notify, entry.daily, entry.edited_at) == (True, False, None)
    print(None, file=sys.stderr)


def test_first_note_creates_the_file_without_a_backup(tmp_path):
    """A missing file is created, so there is nothing to back up.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    path = tmp_path / "new" / "notes.json"
    path.parent.mkdir()
    result = edit(path, "note-add", "--text=First")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["backup_file"] is None
    assert NotesStore(path).read_newest_first() == ["First"]
    print(None, file=sys.stderr)


def test_update_changes_only_the_named_fields(notes):
    """Named fields change, unknown and unnamed fields stay, and clearing works.

    Parameters: notes - stored notes.
    Returns: None.
    """
    print(f"notes={notes}", file=sys.stderr)
    before = json.loads(notes.read_text(encoding="utf-8"))
    result = edit(notes, "note-update", "--id=waiting", "--text=New words", f"--deadline={DEADLINE}", "--clear-notify")
    assert result.returncode == 0, result.stderr
    answer = json.loads(result.stdout)
    assert (answer["status"], answer["collection"]) == ("updated", "blocked_notes")
    assert json.loads(Path(answer["backup_file"]).read_text(encoding="utf-8")) == before
    after = json.loads(notes.read_text(encoding="utf-8"))
    changed = after["blocked_notes"][0]
    assert changed["edited_at"] is not None
    wanted = {"text": "New words", "deadline": DEADLINE, "notified_at": None, "notify": False}
    expected = before["blocked_notes"][0] | wanted | {"edited_at": changed["edited_at"]}
    assert {name: changed[name] for name in expected} == expected
    before["blocked_notes"] = after["blocked_notes"]
    assert after == before

    cleared = ("--clear-project", "--clear-deadline", "--clear-priority", "--clear-skills", "--notify")
    result = edit(notes, "note-update", "--id", "waiting", *cleared)
    assert result.returncode == 0, result.stderr
    note = json.loads(result.stdout)["note"]
    assert note == {
        "id": "waiting",
        "text": "New words",
        "project": None,
        "deadline": None,
        "notify": True,
        "priority": None,
        "dispatch_skills": [],
    }
    print(None, file=sys.stderr)


@pytest.mark.parametrize(
    ("command", "options", "detail"),
    [
        ("note-add", ["--text= \t"], "note text must not be blank"),
        ("note-update", ["--id=open", "--text= "], "note text must not be blank"),
        ("note-update", ["--id=open"], "at least one field must be supplied"),
        ("note-update", ["--id=finished", "--notify"], "unknown editable note id: finished"),
        ("note-update", ["--id=open", "--project=none"], "unknown notes project: none"),
    ],
)
def test_refused_change_leaves_the_notes_alone(notes, command, options, detail):
    """A refused change explains itself in JSON and writes nothing.

    Parameters: notes - stored notes; command, options - the request; detail - expected reason.
    Returns: None.
    """
    print(f"notes={notes} command={command} options={options} detail={detail}", file=sys.stderr)
    before = notes.read_bytes()
    result = edit(notes, command, *options)
    assert (result.returncode, result.stdout) == (1, "")
    assert json.loads(result.stderr) == {"status": "error", "detail": detail}
    assert notes.read_bytes() == before
    assert not (notes.parent / "state").exists()
    print(None, file=sys.stderr)


def test_event_note_refuses_a_deadline(notes):
    """An event already has its time.

    Parameters: notes - stored notes.
    Returns: None.
    """
    print(f"notes={notes}", file=sys.stderr)
    document = json.loads(notes.read_text(encoding="utf-8"))
    document["current_notes"][0] |= {"event_date": DEADLINE, "deadline": None}
    notes.write_text(json.dumps(document), encoding="utf-8")
    result = edit(notes, "note-update", "--id=open", f"--deadline={DEADLINE}")
    assert result.returncode == 1
    assert json.loads(result.stderr)["detail"] == "event notes cannot also carry a deadline"
    print(None, file=sys.stderr)


def test_project_is_found_by_its_checkout(notes):
    """A folder inside a project's repository names that project.

    Parameters: notes - stored notes.
    Returns: None.
    """
    print(f"notes={notes}", file=sys.stderr)
    folder = notes.parent / "checkout"
    folder.mkdir()
    document = json.loads(notes.read_text(encoding="utf-8"))
    document["projects"][0]["path"] = str(folder)
    document["current_notes"][0]["project"] = None
    notes.write_text(json.dumps(document), encoding="utf-8")
    result = edit(notes, "note-update", "--id=open", f"--project={folder}/../checkout")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["note"]["project"] == document["projects"][0]["id"]
    print(None, file=sys.stderr)


def test_shared_notes_are_committed_once(tmp_path, isolated):  # noqa: F811
    """A change to the application's copy becomes one commit.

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
    session.parent.mkdir(parents=True, exist_ok=True)
    document = document_for(CURRENT_VERSION)
    document["current_notes"] = [note_for(CURRENT_VERSION, "open")]
    session.write_text(json.dumps(document), encoding="utf-8")
    settings = {"KBW_NOTES_FILE": str(session), "KBW_PROJECT_DIR": str(tmp_path / "project")}
    for command, options, subject in (
        ("note-add", ["--text=Shared"], "Add note"),
        ("note-update", ["--id=open", "--text=Changed"], "Update note"),
    ):
        count = int(repositories.git(repositories.local, "rev-list", "--count", "HEAD"))
        result = run_pa(tmp_path, tmp_path / "cache", command, *options, **settings)
        assert result.returncode == 0, result.stderr
        assert "not fully synchronized" not in result.stderr
        assert (repositories.local / "notes.json").read_bytes() == session.read_bytes()
        assert repositories.git(repositories.local, "log", "-1", "--pretty=%s").strip() == subject
        assert int(repositories.git(repositories.local, "rev-list", "--count", "HEAD")) == count + 1
    print(None, file=sys.stderr)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("today", "2026-08-29T09:00+03:00"),
        ("tomorrow", "2026-08-30T09:00+03:00"),
        ("next monday 17:30", "2026-08-31T17:30+03:00"),
        ("2026-08-29 18:00", "2026-08-29T18:00+03:00"),
    ],
)
def test_deadline_phrase_uses_the_local_calendar(phrase, expected):
    """Phrases become an exact local moment.

    Parameters: phrase - what the user wrote; expected - the stored moment.
    Returns: None.
    """
    print(f"phrase={phrase} expected={expected}", file=sys.stderr)
    now = datetime.fromisoformat("2026-08-29T12:00:00+03:00")
    found = resolve_deadline(phrase, now=now).replace(tzinfo=None).isoformat(timespec="minutes")
    assert found == expected[:16]
    print(None, file=sys.stderr)


@pytest.mark.parametrize("phrase", ["jan 15 8:00", "jul 15 8.00", "maanantai klo 8:00"])
def test_deadline_phrase_is_stored_with_the_offset_of_its_date(notes, phrase):
    """Winter and summer deadlines keep their local time, without Python.

    Parameters: notes - stored notes; phrase - what the user wrote.
    Returns: None.
    """
    print(f"notes={notes} phrase={phrase}", file=sys.stderr)
    result = edit(notes, "note-update", "--id=open", f"--deadline={phrase}", TZ="Europe/Helsinki")
    assert result.returncode == 0, result.stderr
    stored = datetime.fromisoformat(json.loads(result.stdout)["note"]["deadline"])
    local = stored.replace(tzinfo=ZoneInfo("Europe/Helsinki"))
    assert (stored.hour, stored.minute) == (8, 0)
    assert stored.utcoffset() == local.utcoffset()
    print(None, file=sys.stderr)


def test_python_resolves_the_deadline_before_the_native_command(notes, monkeypatch, capsys):
    """Every option reaches the native program and a bad phrase stops earlier.

    Parameters: notes - stored notes; monkeypatch - program and argument override; capsys - output.
    Returns: None.
    """
    print(f"notes={notes} monkeypatch={monkeypatch} capsys={capsys}", file=sys.stderr)
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, args: calls.append(args[1:]))
    add = ["note-add", "--text", "- dash", "--deadline", "2030-01-02T09:30:59+02:00", "--skill", "a", "--skill", "b"]
    monkeypatch.setattr("sys.argv", ["pa", *add])
    handle_note_add(CLIArgumentsParser().parse())
    change = ["note-update", "--id", "open", "--clear-project", "--clear-skills", "--clear-notify"]
    monkeypatch.setattr("sys.argv", ["pa", *change])
    handle_note_update(CLIArgumentsParser().parse())
    assert calls == [
        ["note-add", "--text=- dash", f"--deadline={DEADLINE}", "--skill=a", "--skill=b"],
        ["note-update", "--id=open", "--clear-project", "--clear-skills", "--clear-notify"],
    ]
    monkeypatch.setattr("sys.argv", ["pa", "note-add", "--text=x", "--deadline=gibberish"])
    capsys.readouterr()
    with pytest.raises(SystemExit):
        handle_note_add(CLIArgumentsParser().parse())
    assert '"detail": "could not parse deadline phrase: gibberish"' in capsys.readouterr().err
    assert len(calls) == 2
    print(None, file=sys.stderr)
