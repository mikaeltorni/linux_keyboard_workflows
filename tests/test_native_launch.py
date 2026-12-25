"""Public behavior of the native ``pa add-in-progress`` command."""

import json
import sys

import pytest

from src.notes.notes_store import NotesStore
from tests.native_tools import run_pa
from tests.notes_documents import CURRENT_VERSION, document_for
from tests.test_in_progress_cli_support import fake_tmux
from tests.test_native_reports import Repositories, isolated  # noqa: F401


def launch(folder, *options, **settings):
    """Record one prompt with the real command and no tmux server.

    Parameters: folder - isolated folder; options - command options; settings - extra environment.
    Returns: the completed process.
    """
    print(f"folder={folder} options={options} settings={settings}", file=sys.stderr)
    programs = folder / "programs"
    programs.mkdir(exist_ok=True)
    settings = {"KBW_NOTES_FILE": str(folder / "notes.json"), **settings}
    result = run_pa(folder, folder / "cache", "add-in-progress", *options, path=fake_tmux(programs), **settings)
    print(result, file=sys.stderr)
    return result


def write_notes(folder, **fields):
    """Store synthetic notes.

    Parameters: folder - isolated folder; fields - document fields to replace.
    Returns: the path of the notes.
    """
    print(f"folder={folder} fields={fields}", file=sys.stderr)
    path = folder / "notes.json"
    path.write_text(json.dumps(document_for(CURRENT_VERSION) | fields), encoding="utf-8")
    print(path, file=sys.stderr)
    return path


def test_launch_answers_one_line_and_names_similar_notes(tmp_path):
    """Launchers read one JSON line; the user sees similar notes on the error stream.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    assert launch(tmp_path, "--text=Repair the login page").returncode == 0
    result = launch(tmp_path, "--text", "Repair the\nlogin  page", "--harness", "ca", "--model=m", "--effort=ultra")
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 1
    answer = json.loads(result.stdout)
    assert [note["score"] for note in answer["similar_notes"]] == [1.0]
    assert "Closest existing notes:" in result.stderr
    stored = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))["in_progress_notes"][-1]
    assert (stored["id"], stored["text"], stored["terminal_launch"]) == (answer["note_id"], "Repair the login page", True)
    assert (stored["agent_harness"], stored["agent_model"], stored["agent_effort"]) == ("ca", "m", "ultra")
    assert len(NotesStore(path=tmp_path / "notes.json", collection="in_progress_notes").read_entries_sorted()) == 2
    print(None, file=sys.stderr)


@pytest.mark.parametrize("project", ["--project-id=", "--project-id=gone", "--project-path=/missing/folder"])
def test_launch_without_a_known_project_stays_untagged(tmp_path, project):
    """A project that cannot be named never stops the prompt from being stored.

    Parameters: tmp_path - isolated folder; project - project option.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} project={project}", file=sys.stderr)
    path = write_notes(tmp_path)
    result = launch(tmp_path, "--text=New prompt", project)
    assert result.returncode == 0, result.stderr
    assert json.loads(path.read_text(encoding="utf-8"))["in_progress_notes"][-1]["project"] is None
    print(None, file=sys.stderr)


@pytest.mark.parametrize("content, option, detail", [
    (None, "--effort=bogus", "unknown note agent_effort: 'bogus'"),
    ("{", "--effort=low", "notes"),
])
def test_refused_launch_changes_nothing(tmp_path, content, option, detail):
    """A wrong effort or damaged notes fail with a reason and leave the file alone.

    Parameters: tmp_path - isolated folder; content - damaged notes, if any; option - extra option; detail - reason.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} content={content} option={option} detail={detail}", file=sys.stderr)
    path = write_notes(tmp_path)
    if content is not None:
        path.write_text(content, encoding="utf-8")
    before = path.read_bytes()
    result = launch(tmp_path, "--text=New prompt", option)
    assert (result.returncode, result.stdout) == (1, "")
    assert detail in result.stderr
    assert path.read_bytes() == before
    print(None, file=sys.stderr)


def test_unknown_folder_is_handed_to_python_before_writing(tmp_path):
    """Only the Python application can ask about a new project folder.

    Parameters: tmp_path - isolated folder.
    Returns: None.
    """
    print(f"tmp_path={tmp_path}", file=sys.stderr)
    path = write_notes(tmp_path)
    before = path.read_bytes()
    programs = tmp_path / "programs"
    programs.mkdir()
    python = programs / "pa-python"
    python.write_text('#!/bin/sh\necho "python $*"\n', encoding="utf-8")
    python.chmod(0o755)
    folder = tmp_path / "new project"
    folder.mkdir()
    options = ("--text=New prompt", f"--project-path={folder}")
    result = launch(tmp_path, *options, PATH=fake_tmux(programs))
    assert result.stdout == f"python add-in-progress {' '.join(options)}\n"
    assert path.read_bytes() == before
    print(None, file=sys.stderr)


def test_launch_is_committed_once_with_its_filters(tmp_path, isolated):  # noqa: F811
    """A shared launch widens the hiding filter and makes one commit.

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
    session.parent.mkdir(parents=True)
    write_notes(tmp_path, browse_filters={
        "projects": [], "groups": [], "tags": [], "harness": ["oa"], "model": [], "effort": ["low"],
    }).rename(session)
    count = int(repositories.git(repositories.local, "rev-list", "--count", "HEAD"))
    result = launch(tmp_path, "--text=Shared prompt", "--harness=ca", KBW_NOTES_FILE=str(session),
                    KBW_NOTES_SESSION_FILE=str(session), KBW_PROJECT_DIR=str(tmp_path / "project"))
    assert result.returncode == 0, result.stderr
    assert "not fully synchronized" not in result.stderr
    filters = json.loads(session.read_text(encoding="utf-8"))["browse_filters"]
    assert (filters["harness"], filters["effort"], filters["model"]) == (["ca", "oa"], ["__none__", "low"], [])
    assert int(repositories.git(repositories.local, "rev-list", "--count", "HEAD")) == count + 1
    assert (repositories.local / "notes.json").read_bytes() == session.read_bytes()
    print(None, file=sys.stderr)
