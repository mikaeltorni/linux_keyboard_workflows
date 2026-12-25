"""Public behavior of the native ``pa mark-in-progress-transferred`` command."""

import fcntl
import hashlib
import json
import subprocess
import sys

import pytest

from src.cli import CLIArgumentsParser
from src.cli_handlers import handle_mark_in_progress_transferred
from src.notes.notes_store import NotesStore
from tests.native_tools import run_pa, tool
from tests.notes_documents import CURRENT_VERSION, document_for, note_for
from tests.test_native_reports import Repositories, isolated  # noqa: F401

COMMAND = "mark-in-progress-transferred"
RECEIVER = ("--harness", "ca", "--model", "gpt-6-astra", "--effort", " HIGH ",
            "--codex-instance", "2", "--worktree", "/repo/new")
MOVED = {"agent_harness": "ca", "agent_model": "gpt-6-astra", "agent_effort": "high",
         "agent_codex_instance": 2, "agent_worktree": "/repo/new"}


def write(path, version=CURRENT_VERSION):
    """Store two in-progress notes with fields from other versions.

    Parameters: path - notes document; version - schema version.
    Returns: the stored document.
    """
    print(f"path={path} version={version}", file=sys.stderr)
    document = document_for(version, notes=1)
    document["in_progress_notes"] = [note_for(version, "a"), note_for(version, "b")]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    print("<private>", file=sys.stderr)
    return document


def mark(tmp_path, path, *options, note="a", **settings):
    """Mark one note where the Python application is unavailable.

    Parameters: tmp_path - isolated folder; path - notes document; options - receiver options;
    note - note id; settings - extra environment.
    Returns: the completed process.
    """
    print(f"tmp_path={tmp_path} path={path} options={options} note={note} settings={settings}", file=sys.stderr)
    result = run_pa(tmp_path, tmp_path / "cache", COMMAND, "--id", note,
                    f"--notes-file={path}", *options, **settings)
    print(result, file=sys.stderr)
    return result


@pytest.mark.parametrize("version", [20, CURRENT_VERSION])
def test_transfer_without_receiver_matches_the_application(tmp_path, isolated, version):  # noqa: F811
    """The application and the command store the same document.

    Parameters: tmp_path - isolated folder; isolated - settings file; version - schema version.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated} version={version}", file=sys.stderr)
    python, native = tmp_path / "python/notes.json", tmp_path / "native/notes.json"
    write(python, version)
    write(native, version)
    NotesStore(python, collection="in_progress_notes").set_agent_transferred_by_id("a", True)
    result = mark(tmp_path, native)
    assert (result.returncode, result.stdout) == (0, '{"marked": true, "note_id": "a"}\n'), result.stderr
    assert native.read_bytes() == python.read_bytes()
    print(None, file=sys.stderr)


def test_receiver_changes_only_the_agent_fields(tmp_path, isolated):  # noqa: F811
    """The receiving agent replaces the old one; other notes and unknown fields stay.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    path = tmp_path / "notes.json"
    write(path)
    assert mark(tmp_path, path).returncode == 0
    before = json.loads(path.read_text(encoding="utf-8"))
    assert mark(tmp_path, path, *RECEIVER).returncode == 0
    after = json.loads(path.read_text(encoding="utf-8"))
    before["in_progress_notes"][0].update(MOVED)
    assert after == before
    assert after["in_progress_notes"][0]["system_tags"].count("context-transfer") == 1
    assert mark(tmp_path, path, "--harness=cca", "--codex-instance=2").returncode == 0
    note = json.loads(path.read_text(encoding="utf-8"))["in_progress_notes"][0]
    assert {name: note[name] for name in MOVED} == dict.fromkeys(MOVED) | {"agent_harness": "cca"}
    print(None, file=sys.stderr)


@pytest.mark.parametrize("options", [
    {"note": "missing"}, {"note": ""}, {"options": ("--harness", "ca", "--effort", "huge")},
    {"options": ("--harness", "ca", "--codex-instance=-1")}, {"broken": True},
])
def test_rejected_transfer_leaves_the_notes_unchanged(tmp_path, isolated, options):  # noqa: F811
    """A rejected command answers ``marked: false`` and exits with one.

    Parameters: tmp_path - isolated folder; isolated - settings file; options - rejected input.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated} options={options}", file=sys.stderr)
    path, note = tmp_path / "notes.json", options.get("note", "a")
    write(path)
    if options.get("broken"):
        path.write_text("{", encoding="utf-8")
    before = path.read_bytes()
    result = mark(tmp_path, path, *options.get("options", ()), note=note)
    assert result.returncode == 1
    assert json.loads(result.stdout) == {"marked": False, "note_id": note}
    assert "the note was not marked" in result.stderr
    assert path.read_bytes() == before
    print(None, file=sys.stderr)


@pytest.mark.parametrize(("commit", "push", "visibility"), [
    ("true", "true", "PRIVATE"), ("true", "true", "PUBLIC"), ("true", "false", "PRIVATE"),
    ("false", "true", "PRIVATE"),
])
def test_running_copy_is_committed_to_the_repository(tmp_path, monkeypatch, isolated, commit, push, visibility):  # noqa: F811
    """A change to the application's copy is saved, committed and pushed as configured.

    Parameters: tmp_path - isolated folder; monkeypatch - environment override; isolated - settings
    file; commit - automatic commits; push - automatic pushes; visibility - GitHub's answer.
    Returns: None
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} isolated={isolated} commit={commit} push={push} visibility={visibility}", file=sys.stderr)
    monkeypatch.setenv("GH_VISIBILITY", visibility)
    folder = tmp_path / "work"
    folder.mkdir()
    repositories = Repositories(folder)
    isolated.write_text(
        f"mode=git\nrepo_dir={repositories.local}\nrepo_slug=owner/notes\n"
        f"auto_commit={commit}\nauto_push={push}\n", encoding="utf-8")
    session = tmp_path / "project/.notes-session/notes.json"
    write(session)
    saved = repositories.local / "notes.json"
    before = saved.read_bytes()
    result = mark(tmp_path, session, *RECEIVER)
    assert result.returncode == 0, result.stderr
    subject = repositories.git(repositories.local, "log", "-1", "--pretty=%s").strip()
    remote = repositories.git(repositories.local.parent / "remote.git", "log", "-1", "--pretty=%s", "master").strip()
    if commit == "true":
        assert saved.read_bytes() == session.read_bytes()
        assert subject == "Retarget transferred note"
        marker = session.with_name(".notes.json.baseline").read_bytes()
        assert marker == (hashlib.sha256(str(saved.resolve()).encode()).hexdigest().encode()
                          + hashlib.sha256(session.read_bytes()).digest())
    else:
        assert saved.read_bytes() == before
        assert subject == "base"
    pushed = (commit, push, visibility) == ("true", "true", "PRIVATE")
    assert remote == ("Retarget transferred note" if pushed else "base")
    assert ("not fully synchronized" in result.stderr) == (visibility == "PUBLIC")
    # A document outside the running application is never committed.
    other = tmp_path / "other/notes.json"
    write(other)
    history = repositories.git(repositories.local, "rev-parse", "HEAD")
    assert mark(tmp_path, other).returncode == 0
    assert repositories.git(repositories.local, "rev-parse", "HEAD") == history
    print(None, file=sys.stderr)


def test_commit_never_holds_the_repository_while_waiting_for_notes(tmp_path, isolated):  # noqa: F811
    """The application may lock the notes first and the repository second.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    folder = tmp_path / "work"
    folder.mkdir()
    repositories = Repositories(folder)
    isolated.write_text(
        f"mode=git\nrepo_dir={repositories.local}\nrepo_slug=owner/notes\nauto_commit=true\n",
        encoding="utf-8")
    session = tmp_path / "project/.notes-session/notes.json"
    write(session)
    locks = tmp_path / "runtime/phrase-automation/locks"
    locks.mkdir(parents=True)
    handles = [open(locks / f"{hashlib.sha256(str(path.resolve()).encode()).hexdigest()}.lock", "a")
               for path in (repositories.local / "notes.json", repositories.local / ".git")]
    fcntl.flock(handles[0], fcntl.LOCK_EX)
    process = subprocess.Popen(
        [str(tool("pa")), COMMAND, "--id", "a", "--notes-file", str(session)],
        stdout=subprocess.PIPE, text=True)
    with pytest.raises(subprocess.TimeoutExpired):
        process.wait(timeout=2)
    # Blocks forever, and so fails by timeout, if the command keeps the repository.
    subprocess.run(["flock", "-w", "5", handles[1].name, "true"], check=True)
    for handle in handles:
        handle.close()
    assert process.communicate(timeout=20)[0] == '{"marked": true, "note_id": "a"}\n'
    assert repositories.git(repositories.local, "log", "-1", "--pretty=%s").strip() == "Mark note transferred"
    print(None, file=sys.stderr)


@pytest.mark.parametrize("spelling,changed", [
    (["--harn", "ca", "--codex", "1_0"], {"--harness": "ca", "--codex-instance": "10"}),
    (["--worktree=-odd", "--model", "m"], {"--worktree": "-odd", "--model": "m"}),
])
def test_python_hands_parsed_options_to_the_native_command(monkeypatch, spelling, changed):
    """Shortened options reach the native program in full, so it never hands them back.

    Parameters: monkeypatch - program and argument override; spelling - typed options;
    changed - forwarded values that are not defaults.
    Returns: None
    """
    print(f"monkeypatch={monkeypatch} spelling={spelling} changed={changed}", file=sys.stderr)
    calls = []
    monkeypatch.setattr("src.cli_handlers.os.execv", lambda program, args: calls.append(args))
    monkeypatch.setattr(sys, "argv", ["pa", COMMAND, "--id=a", "--notes-file=n.json", *spelling])

    handle_mark_in_progress_transferred(CLIArgumentsParser().parse())

    expected = {
        "--id": "a", "--notes-file": "n.json", "--harness": "", "--model": "",
        "--effort": "", "--worktree": "", "--codex-instance": "0", **changed,
    }
    assert calls[0][:2] == ["pa", COMMAND]
    assert dict(option.split("=", 1) for option in calls[0][2:]) == expected
    print(None, file=sys.stderr)


def test_empty_id_never_matches_a_note(tmp_path, isolated):  # noqa: F811
    """A stored note with an empty id is not marked by an empty request.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    path = tmp_path / "notes.json"
    document = write(path)
    document["in_progress_notes"][0]["id"] = ""
    path.write_text(json.dumps(document), encoding="utf-8")
    before = path.read_bytes()
    result = mark(tmp_path, path, note="")
    assert result.returncode == 1 and path.read_bytes() == before
    print(None, file=sys.stderr)


def test_repaired_summaries_are_committed(tmp_path, isolated):  # noqa: F811
    """Clearing shared summaries in the application's copy commits the result once.

    Parameters: tmp_path - isolated folder; isolated - settings file.
    Returns: None
    """
    print(f"tmp_path={tmp_path} isolated={isolated}", file=sys.stderr)
    folder = tmp_path / "work"
    folder.mkdir()
    repositories = Repositories(folder)
    isolated.write_text(
        f"mode=git\nrepo_dir={repositories.local}\nrepo_slug=owner/notes\nauto_commit=true\n",
        encoding="utf-8",
    )
    session = tmp_path / "project/.notes-session/notes.json"
    document = write(session)
    for value in document["in_progress_notes"]:
        value["agent_task"] = "Kitty filter - wt-kitty"
    session.write_text(json.dumps(document), encoding="utf-8")
    arguments = ("ata", "--fix", f"--notes-file={session}")
    for expected in ("1 AI task summary(s)", "No AI task summary"):
        result = run_pa(tmp_path, tmp_path / "cache", *arguments)
        assert result.returncode == 0 and expected in result.stdout, result.stderr
    assert (repositories.local / "notes.json").read_bytes() == session.read_bytes()
    log = repositories.git(repositories.local, "log", "--pretty=%s").split("\n")
    assert log.count("Clear duplicated agent task summary") == 1
    print(None, file=sys.stderr)
