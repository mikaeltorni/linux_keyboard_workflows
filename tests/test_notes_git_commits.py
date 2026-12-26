"""Commits, pushes and locking of the private notes repository."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from dataclasses import replace

import pytest

from src.notes.git_sync import NotesGitSync
from src.notes.notes_store import NotesStore
from tests.notes_repository import NotesRepository, wait_for


@pytest.fixture
def repository(tmp_path, monkeypatch) -> NotesRepository:
    """Create a private repository.

    Parameters: tmp_path - empty folder; monkeypatch - environment override.
    Returns: the repository.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    result = NotesRepository(tmp_path, monkeypatch)
    print(result)
    return result


def _start(work) -> threading.Thread:
    """Run work in a thread.

    Parameters: work - function without parameters.
    Returns: the started thread.
    """
    print(f"work={work}")
    result = threading.Thread(target=work, daemon=True)
    result.start()
    print(result)
    return result


@pytest.mark.parametrize(("visibility", "pushed"), [("PRIVATE", True), ("PUBLIC", False), ("", False)])
def test_only_a_private_repository_receives_notes(tmp_path, monkeypatch, visibility, pushed):
    """Notes are committed, and leave the computer only for a private repository.

    Parameters: tmp_path - empty folder; monkeypatch - environment override;
        visibility - GitHub's answer; pushed - whether the remote gets the commit.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} visibility={visibility} pushed={pushed}")
    repository = NotesRepository(tmp_path, monkeypatch, visibility)
    repository.write("task")
    assert NotesGitSync(repository.config()).record_change("Update notes") is pushed
    assert repository.subjects() == ["Update notes"]
    assert repository.published() is pushed
    print(None)


def test_unusable_settings_stop_pushes(repository, tmp_path):
    """Lost settings, or settings of another folder, never allow a push.

    Parameters: repository - private repository; tmp_path - its parent folder.
    Returns: None.
    """
    print(f"repository={repository} tmp_path={tmp_path}")
    settings, other = tmp_path / "notes-git.conf", tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    sync = NotesGitSync(replace(repository.config(), config_path=settings))
    for number, text in enumerate([
        None, f"mode=git\nrepo_dir={other}\nrepo_slug=owner/other\nauto_commit=true\nauto_push=true\n",
    ]):
        if text:
            settings.write_text(text, encoding="utf-8")
        repository.write(f"task {number}")
        assert sync.record_change(f"Change {number}") is True
        assert not repository.published()
    assert repository.subjects() == ["Change 1", "Change 0"]
    print(None)


def test_file_commit_leaves_notes_alone(repository):
    """A generated prompt is committed with automatic commits off, without the notes.

    Parameters: repository - private repository.
    Returns: None.
    """
    print(f"repository={repository}")
    flushed = []
    sync = NotesGitSync(
        repository.config(auto_commit=False, auto_push=False), pre_commit_flush=lambda: flushed.append(True),
    )
    prompt = repository.local / "project-prompts" / "demo--id.md"
    prompt.parent.mkdir()
    prompt.write_text("Prompt\n", encoding="utf-8")
    repository.write("unsaved")
    repository.git("add", "notes.json")
    for _ in range(2):  # The second call finds nothing to commit.
        assert sync.record_artifact_change("Update prompt", "project-prompts/demo--id.md") is True
    assert repository.subjects() == ["Update prompt"]
    assert repository.git("show", "--format=", "--name-only", "HEAD") == "project-prompts/demo--id.md"
    assert flushed == []
    print(None)


@pytest.mark.parametrize("path", ["../secret", "/etc/hostname", "a/../../secret", ""])
def test_file_outside_the_repository_is_refused(repository, path):
    """Only files inside the repository can be committed.

    Parameters: repository - private repository; path - refused path.
    Returns: None.
    """
    print(f"repository={repository} path={path}")
    repository.write("unsaved")
    assert NotesGitSync(repository.config()).record_artifact_change("bad", path) is False
    assert repository.subjects() == []
    assert repository.git("diff", "--cached", "--name-only") == ""
    print(None)


def test_commits_of_separate_synchronizers_wait_for_each_other(repository):
    """The application and command-line tools never mix their commits.

    Parameters: repository - private repository.
    Returns: None.
    """
    print(f"repository={repository}")
    started, finish = repository.pause_commits()
    prompt = repository.local / "prompt.md"
    prompt.write_text("Prompt\n", encoding="utf-8")
    repository.write("task")
    config = repository.config(auto_push=False)
    flushed = []
    first = _start(lambda: NotesGitSync(config).record_artifact_change("Prompt", "prompt.md"))
    wait_for(started)
    second = _start(
        lambda: NotesGitSync(config, pre_commit_flush=lambda: flushed.append(True)).record_change("Notes"),
    )
    time.sleep(0.1)
    assert flushed == []
    finish.touch()
    for thread in (first, second):
        thread.join(timeout=5)
    assert flushed == [True]
    assert repository.subjects() == ["Notes", "Prompt"]
    print(None)


def test_agent_change_is_committed_before_another_writer_continues(repository, tmp_path):
    """A resident writer cannot absorb an agent's note before its own commit.

    Parameters: repository - private repository; tmp_path - its parent folder.
    Returns: None.
    """
    print(f"repository={repository} tmp_path={tmp_path}")
    started, finish = repository.pause_commits()
    path = tmp_path / "session-notes.json"
    config = repository.config(auto_push=False)
    repository.write("saved")
    agent, resident = (NotesStore(path, sync=NotesGitSync(config)) for _ in range(2))

    def agent_write() -> None:
        """Add a note in one transaction.

        Parameters: none.
        Returns: None.
        """
        print("parameters=none")
        with agent.mutation_transaction():
            agent.add("agent task")
        print(None)

    first = _start(agent_write)
    wait_for(started)
    second = _start(lambda: resident.add("background summary"))
    time.sleep(0.1)
    assert second.is_alive()
    texts = [note["text"] for note in json.loads(path.read_text(encoding="utf-8"))["current_notes"]]
    assert texts == ["agent task"]
    finish.touch()
    for thread in (first, second):
        thread.join(timeout=5)
        assert not thread.is_alive()
    assert set(NotesStore(path).read_newest_first()) == {"agent task", "background summary"}
    print(None)


@pytest.mark.parametrize("recoverable", [True, False])
def test_damaged_repository_is_repaired_or_left_alone(repository, recoverable):
    """Missing objects come back from the remote; otherwise no notes are written.

    Parameters: repository - private repository; recoverable - whether the remote is available.
    Returns: None.
    """
    print(f"repository={repository} recoverable={recoverable}")
    head = repository.git("rev-parse", "HEAD")
    damaged = repository.local / ".git" / "objects" / head[:2] / head[2:]
    damaged.unlink()
    damaged.write_bytes(b"")
    if not recoverable:
        repository.git("remote", "set-url", "origin", str(repository.local.parent / "missing"))
    repository.write("task")
    flushed = []
    sync = NotesGitSync(repository.config(), pre_commit_flush=lambda: flushed.append(True))
    assert sync.record_change("Update notes") is recoverable
    assert flushed == [True] * recoverable
    if recoverable:
        assert repository.subjects() == ["Update notes"]
        assert repository.published()
    else:
        assert damaged.read_bytes() == b"" if damaged.exists() else True
        found = subprocess.run(["git", "cat-file", "-e", head], cwd=repository.local, capture_output=True)
        assert found.returncode
    print(None)


@pytest.mark.parametrize(("steps", "subject"), [
    (["Tag"], "Tag"),
    (["Tag", "Tag", "Tag"], "Tag (x3)"),
    (["Tag", "Tag", "Rank"], "Tag (x2); Rank"),
    (["Edit", "(", "Tag", "Tag", ")", "Rank"], "Edit; Tag (x2); Rank"),
    ([], None),
])
def test_batch_becomes_one_commit(repository, steps, subject):
    """Changes made in one batch are committed together when the outer batch ends.

    Parameters: repository - private repository; steps - messages, or parentheses for an
        inner batch; subject - expected commit, or None for no commit.
    Returns: None.
    """
    print(f"repository={repository} steps={steps} subject={subject}")
    sync = NotesGitSync(repository.config())
    sync.begin_batch()
    for number, step in enumerate(steps):
        if step == "(":
            sync.begin_batch()
        elif step == ")":
            assert sync.end_batch() is True
        else:
            repository.write(f"task {number}")
            assert sync.record_change(step) is True
    assert repository.subjects() == []
    assert sync.end_batch() is True
    assert sync.end_batch() is True  # Ending again changes nothing.
    assert repository.subjects() == ([subject] if subject else [])
    assert repository.published()
    print(None)


def test_pull_keeps_local_files_and_joins_notes(repository, tmp_path):
    """A conflict keeps both sides' notes and the local version of other files.

    Parameters: repository - private repository; tmp_path - its parent folder.
    Returns: None.
    """
    print(f"repository={repository} tmp_path={tmp_path}")
    base = repository.git("rev-parse", "HEAD")
    for side in ("remote", "local"):
        repository.write(side)
        (repository.local / "README.md").write_text(f"{side}\n", encoding="utf-8")
        repository.git("add", ".")
        repository.git("commit", "-qm", side)
        if side == "remote":
            repository.git("push", "-q")
            repository.git("reset", "-q", "--hard", base)
    config = replace(repository.config(auto_commit=False, auto_push=False), auto_pull=True)
    assert NotesGitSync(config).pull() is True
    notes = json.loads((repository.local / "notes.json").read_text(encoding="utf-8"))["current_notes"]
    assert {note["id"] for note in notes} == {"local", "remote"}
    assert (repository.local / "README.md").read_text(encoding="utf-8") == "local\n"
    assert repository.subjects()[0] == "Merge remote notes updates"
    assert not repository.published()
    print(None)
