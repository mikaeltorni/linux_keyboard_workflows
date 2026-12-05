"""Tests for private Git-backed notes storage."""

from __future__ import annotations

import json
import subprocess
from subprocess import CompletedProcess

import pytest

from scripts import setup_notes_git
from src.notes.document_merge import merge_notes_documents
from src.notes.git_sync import (
    NotesGitConfig,
    NotesGitSync,
    read_notes_auto_pull,
    write_notes_auto_pull,
)
from src.notes.notes_store import NotesStore


def test_merge_notes_documents_is_additive_and_preserves_opaque_metadata():
    target = {
        "version": 7,
        "future_state": {"local": True},
        "current_notes": [{"id": "same", "text": "same", "priority": None}],
        "used_notes": [],
        "projects": [{"id": "p1", "name": "Alpha"}],
    }
    source = {
        "version": 999,
        "future_state": {"remote": True},
        "current_notes": [
            {"id": "same", "text": "same", "priority": "high", "remote_only": True},
            {"id": "remote", "text": "remote"},
        ],
        "used_notes": [],
        "projects": [{"id": "p2", "name": "Beta"}],
        "unknown_remote": {"kept": "yes"},
    }

    assert merge_notes_documents(target, source) is True
    assert target["version"] == 7
    assert target["future_state"] == {"local": True, "remote": True}
    assert target["current_notes"][0]["priority"] == "high"
    assert target["current_notes"][0]["remote_only"] is True
    assert [note["id"] for note in target["current_notes"]] == ["same", "remote"]
    assert target["unknown_remote"] == {"kept": "yes"}
    assert [project["name"] for project in target["projects"]] == ["Alpha", "Beta"]


def test_autopull_resolves_notes_and_non_notes_conflicts(tmp_path):
    calls: list[list[str]] = []
    local = {
        "version": 8,
        "current_notes": [{"id": "local", "text": "local"}],
        "used_notes": [],
        "future": {"local": True},
    }
    remote = {
        "version": 42,
        "current_notes": [{"id": "remote", "text": "remote"}],
        "used_notes": [],
        "future": {"remote": True},
    }

    def run(command, **_kwargs):
        calls.append(list(command))
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 0, stdout="head\n", stderr="")
        if command[:3] == ["git", "fsck", "--connectivity-only"]:
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ["git", "symbolic-ref", "--short"]:
            return CompletedProcess(command, 0, stdout="main\n", stderr="")
        if command[:4] == ["git", "config", "--get", "branch.main.remote"]:
            return CompletedProcess(command, 0, stdout="origin\n", stderr="")
        if command[:3] == ["git", "fetch", "--prune"]:
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:2] == ["git", "merge"]:
            return CompletedProcess(command, 1, stdout="", stderr="CONFLICT")
        if command[:5] == ["git", "diff", "--name-only", "--diff-filter=U"]:
            return CompletedProcess(command, 0, stdout="notes.json\nREADME.md\n", stderr="")
        if command[:2] == ["git", "show"]:
            document = local if command[2] == "HEAD:notes.json" else remote
            return CompletedProcess(command, 0, stdout=json.dumps(document), stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    config = NotesGitConfig("git", tmp_path, "owner/notes", False, False, auto_pull=True)
    sync = NotesGitSync(config, runner=run)

    assert sync.pull() is True
    assert [
        "git", "fetch", "--prune", "origin", "main",
    ] in calls
    assert ["git", "checkout", "--ours", "--", "README.md"] in calls
    assert ["git", "add", "--", "notes.json"] in calls
    assert ["git", "commit", "-m", "Merge remote notes updates"] in calls


def test_autopull_resolves_a_real_diverged_notes_checkout(tmp_path):
    """A real Git conflict becomes one valid additive notes commit."""
    remote = tmp_path / "remote.git"
    local = tmp_path / "local"
    peer = tmp_path / "peer"

    def git(cwd, *args):
        return subprocess.run(
            ["git", *args], cwd=cwd, text=True, capture_output=True, check=True
        )

    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    git(tmp_path, "clone", str(remote), str(local))
    git(local, "config", "user.name", "Autopull test")
    git(local, "config", "user.email", "autopull@example.invalid")
    (local / "notes.json").write_text(
        json.dumps({"version": 1, "current_notes": [], "used_notes": [], "projects": []}, indent=2) + "\n",
        encoding="utf-8",
    )
    (local / "README.md").write_text("notes\n", encoding="utf-8")
    git(local, "add", "notes.json", "README.md")
    git(local, "commit", "-m", "base")
    git(local, "push", "-u", "origin", "master")
    git(tmp_path, "clone", str(remote), str(peer))
    git(peer, "config", "user.name", "Autopull peer")
    git(peer, "config", "user.email", "peer@example.invalid")

    local_document = json.loads((local / "notes.json").read_text(encoding="utf-8"))
    local_document["current_notes"].append({"id": "local", "text": "local"})
    (local / "notes.json").write_text(json.dumps(local_document, indent=2) + "\n", encoding="utf-8")
    git(local, "add", "notes.json")
    git(local, "commit", "-m", "local note")

    local_document["current_notes"].append({"id": "local-uncommitted", "text": "local uncommitted"})
    (local / "notes.json").write_text(json.dumps(local_document, indent=2) + "\n", encoding="utf-8")

    peer_document = json.loads((peer / "notes.json").read_text(encoding="utf-8"))
    peer_document["current_notes"].append({"id": "remote", "text": "remote"})
    (peer / "notes.json").write_text(json.dumps(peer_document, indent=2) + "\n", encoding="utf-8")
    git(peer, "add", "notes.json")
    git(peer, "commit", "-m", "remote note")
    git(peer, "push", "origin", "master")

    config = NotesGitConfig(mode="git", repo_dir=local, auto_pull=True)
    assert NotesGitSync(config).pull() is True

    merged = json.loads((local / "notes.json").read_text(encoding="utf-8"))
    assert {note["id"] for note in merged["current_notes"]} == {
        "local", "local-uncommitted", "remote",
    }
    assert merged["version"] == 1
    assert "U" not in git(local, "status", "--porcelain").stdout
    assert git(local, "log", "-1", "--pretty=%s").stdout.strip() == "Merge remote notes updates"


def _fake_setup_runner(calls, *, visibility="PRIVATE", repo_exists=True):
    """Simulate git/gh for setup_private_repo while recording every command."""

    def fake_run(command, *, cwd=None, text=None, capture_output=None, check=None):
        calls.append(list(command))
        if command[:3] == ["gh", "repo", "view"]:
            if "visibility" in command:
                if not repo_exists and not any(c[:3] == ["gh", "repo", "create"] for c in calls):
                    return CompletedProcess(command, 1, stdout="", stderr="not found")
                return CompletedProcess(command, 0, stdout=f"{visibility}\n", stderr="")
            if "sshUrl" in command:
                return CompletedProcess(command, 0, stdout="git@github.com:owner/notes.git\n", stderr="")
            return CompletedProcess(command, 0, stdout="owner/notes\n", stderr="")
        if command[:4] == ["git", "diff", "--cached", "--quiet"]:
            return CompletedProcess(command, 1, stdout="", stderr="")
        if command[:2] == ["git", "remote"] and len(command) == 2:
            return CompletedProcess(command, 0, stdout="", stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    return fake_run


def test_setup_clones_existing_repo_and_never_pushes(tmp_path, monkeypatch):
    """An already-existing private repository is pulled to the machine and
    used as-is instead of being re-initialized from scratch."""
    calls: list[list[str]] = []
    monkeypatch.setattr(setup_notes_git.subprocess, "run", _fake_setup_runner(calls))
    repo_dir = tmp_path / "notes-repo"

    slug = setup_notes_git.setup_private_repo(
        "owner/notes", repo_dir, tmp_path / "notes.txt"
    )

    assert slug == "owner/notes"
    assert not any(command[:2] == ["git", "push"] for command in calls)
    assert ["gh", "repo", "clone", "owner/notes", str(repo_dir)] in calls
    assert ["git", "remote", "add", "origin", "git@github.com:owner/notes.git"] in calls
    assert ["git", "commit", "-m", "Merge local notes into private storage"] in calls
    assert (repo_dir / "notes.json").exists()


def test_setup_creates_missing_repo_as_private(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(
        setup_notes_git.subprocess, "run", _fake_setup_runner(calls, repo_exists=False)
    )

    setup_notes_git.setup_private_repo("my-notes", tmp_path / "repo", tmp_path / "notes.txt")

    assert ["gh", "repo", "create", "my-notes", "--private", "--disable-issues", "--disable-wiki"] in calls
    assert not any(command[:2] == ["gh", "repo", "clone"] for command in calls)
    assert not any(command[:2] == ["git", "push"] for command in calls)


def test_setup_refuses_non_private_repository(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(
        setup_notes_git.subprocess, "run", _fake_setup_runner(calls, visibility="PUBLIC")
    )

    with pytest.raises(RuntimeError, match="not PRIVATE"):
        setup_notes_git.setup_private_repo("owner/notes", tmp_path / "repo", tmp_path / "notes.txt")

    assert not any(command[0] == "git" for command in calls)


def test_setup_rejects_unsafe_repository_names(tmp_path):
    with pytest.raises(ValueError):
        setup_notes_git.setup_private_repo("bad name!", tmp_path / "repo", tmp_path / "notes.txt")


def test_setup_skips_clone_when_local_checkout_exists(tmp_path, monkeypatch):
    calls: list[list[str]] = []
    monkeypatch.setattr(setup_notes_git.subprocess, "run", _fake_setup_runner(calls))
    repo_dir = tmp_path / "repo"
    (repo_dir / ".git").mkdir(parents=True)

    setup_notes_git.setup_private_repo("owner/notes", repo_dir, tmp_path / "notes.txt")

    assert not any(command[:3] == ["gh", "repo", "clone"] for command in calls)
    assert not any(command[:2] == ["git", "init"] for command in calls)


def _note(text, **overrides):
    entry = {
        "id": f"id-{text}",
        "text": text,
        "created_at": "2026-07-01T00:00:00+00:00",
        "deadline": None,
        "notify": True,
        "notified_at": None,
        "priority": None,
        "project": None,
    }
    entry.update(overrides)
    return entry


def test_merge_adds_missing_notes_and_projects_without_duplicates():
    target = {
        "version": 5,
        "current_notes": [_note("shared"), _note("repo only")],
        "used_notes": [],
        "done_notes": [],
        "projects": [{"id": "p1", "name": "Alpha"}],
    }
    source = {
        "version": 5,
        "current_notes": [_note("shared"), _note("source only", priority="high")],
        "used_notes": [_note("old used")],
        "done_notes": [],
        "projects": [{"id": "p1", "name": "Alpha"}, {"id": "p2", "name": "Beta"}],
    }

    assert setup_notes_git.merge_notes_documents(target, source) is True
    texts = [note["text"] for note in target["current_notes"]]
    assert texts == ["shared", "repo only", "source only"]
    assert [note["text"] for note in target["used_notes"]] == ["old used"]
    assert [project["name"] for project in target["projects"]] == ["Alpha", "Beta"]


def test_merge_restores_lost_metadata_on_matching_text():
    """Legacy text-line imports dropped priority/project; the merge restores
    them from the full source document without duplicating the note."""
    target = {"version": 5, "current_notes": [_note("keep me")], "used_notes": [], "done_notes": [], "projects": []}
    source = {
        "version": 5,
        "current_notes": [_note("keep me", priority="high", project="p2", deadline="2026-08-01")],
        "used_notes": [],
        "done_notes": [],
        "projects": [],
    }

    assert setup_notes_git.merge_notes_documents(target, source) is True
    merged = target["current_notes"][0]
    assert merged["priority"] == "high"
    assert merged["project"] == "p2"
    assert merged["deadline"] == "2026-08-01"
    assert len(target["current_notes"]) == 1


def test_merge_does_not_resurrect_notes_moved_to_done():
    target = {"version": 5, "current_notes": [], "used_notes": [], "done_notes": [_note("finished")], "projects": []}
    source = {"version": 5, "current_notes": [_note("finished")], "used_notes": [], "done_notes": [], "projects": []}

    assert setup_notes_git.merge_notes_documents(target, source) is False
    assert target["current_notes"] == []
    assert [note["text"] for note in target["done_notes"]] == ["finished"]


def test_setup_merges_source_json_and_commits(tmp_path, monkeypatch):
    import json

    calls: list[list[str]] = []
    monkeypatch.setattr(setup_notes_git.subprocess, "run", _fake_setup_runner(calls))
    repo_dir = tmp_path / "repo"
    (repo_dir / ".git").mkdir(parents=True)
    (repo_dir / "notes.json").write_text(json.dumps({
        "version": 5, "current_notes": [_note("imported line")],
        "used_notes": [], "done_notes": [], "projects": [],
    }), encoding="utf-8")
    source = tmp_path / "notes.json"
    source.write_text(json.dumps({
        "version": 5,
        "current_notes": [_note("imported line", priority="high"), _note("brand new")],
        "used_notes": [], "done_notes": [],
        "projects": [{"id": "p1", "name": "Alpha"}],
    }), encoding="utf-8")

    setup_notes_git.setup_private_repo("owner/notes", repo_dir, tmp_path / "notes.txt", source)

    document = json.loads((repo_dir / "notes.json").read_text(encoding="utf-8"))
    assert [note["text"] for note in document["current_notes"]] == ["imported line", "brand new"]
    assert document["current_notes"][0]["priority"] == "high"
    assert [project["name"] for project in document["projects"]] == ["Alpha"]
    assert ["git", "commit", "-m", "Merge local notes into private storage"] in calls
    assert not any(command[:2] == ["git", "push"] for command in calls)


def test_missing_config_uses_local_fallback(tmp_path):
    config = NotesGitConfig.load(tmp_path / "missing.conf")

    assert config.notes_path(tmp_path / "notes.json") == tmp_path / "notes.json"


def test_auto_pull_setting_roundtrips_without_dropping_unknown_config(tmp_path):
    config_file = tmp_path / "notes-git.conf"
    config_file.write_text(
        "mode=git\nrepo_dir=/tmp/notes\nrepo_slug=owner/notes\n"
        "auto_commit=true\nauto_push=false\nfuture_setting=keep\n",
        encoding="utf-8",
    )

    assert read_notes_auto_pull(config_file) is False
    assert write_notes_auto_pull(True, config_file) is True
    assert read_notes_auto_pull(config_file) is True
    assert "future_setting=keep" in config_file.read_text(encoding="utf-8")


def test_configured_git_repo_owns_notes_file(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / ".git").mkdir()
    config_file = tmp_path / "notes-git.conf"
    config_file.write_text(
        f"mode=git\nrepo_dir={repo}\nrepo_slug=owner/private-notes\n"
        "auto_commit=true\nauto_push=false\nauto_pull=true\n",
        encoding="utf-8",
    )

    config = NotesGitConfig.load(config_file)

    assert config.notes_path(tmp_path / "fallback.json") == repo / "notes.json"
    assert config.auto_commit is True
    assert config.auto_push is False
    assert config.auto_pull is True


def test_push_is_refused_when_github_repo_is_not_private(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        if command[:3] == ["gh", "repo", "view"]:
            return CompletedProcess(command, 0, stdout="PUBLIC\n", stderr="")
        if command[:4] == ["git", "diff", "--cached", "--quiet"]:
            return CompletedProcess(command, 1, stdout="", stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    assert sync.record_change("Update notes") is False
    assert not any(command[:2] == ["git", "push"] for command in calls)


def test_private_repo_is_committed_and_pushed(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        output = "PRIVATE\n" if command[:3] == ["gh", "repo", "view"] else ""
        returncode = 1 if command[:4] == ["git", "diff", "--cached", "--quiet"] else 0
        return CompletedProcess(command, returncode, stdout=output, stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    assert sync.record_change("Update notes") is True
    assert ["git", "push", "--set-upstream", "origin", "HEAD"] in calls
    assert ["git", "add", "--", "notes.json"] in calls


def test_explicit_artifact_commit_stages_only_markdown_and_skips_notes_flush(tmp_path):
    """Generated prompts commit even with auto-commit off, without touching notes."""
    calls: list[list[str]] = []
    flushed: list[bool] = []

    def run(command, **_kwargs):
        calls.append(command)
        returncode = (
            1
            if command[:4] == ["git", "diff", "--cached", "--quiet"]
            else 0
        )
        return CompletedProcess(command, returncode, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", False, False),
        runner=run,
        pre_commit_flush=lambda: flushed.append(True),
    )

    assert sync.record_artifact_change(
        "Update project system prompt: Demo",
        "project-prompts/demo--project-id.md",
    ) is True
    assert flushed == []
    assert ["git", "add", "--", "project-prompts/demo--project-id.md"] in calls
    assert [
        "git",
        "diff",
        "--cached",
        "--quiet",
        "--",
        "project-prompts/demo--project-id.md",
    ] in calls
    assert [
        "git",
        "commit",
        "-m",
        "Update project system prompt: Demo",
        "--",
        "project-prompts/demo--project-id.md",
    ] in calls
    assert not any("notes.json" in command for command in calls)


def test_artifact_commit_rejects_paths_outside_notes_repo(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, False),
        runner=run,
    )

    assert sync.record_artifact_change("bad", "../notes.json") is False
    assert calls == []


def test_artifact_and_notes_commits_are_serialized(tmp_path):
    """Prompt Git work cannot race the background notes-session flush."""
    import threading
    import time

    calls: list[tuple[str, list[str]]] = []
    artifact_entered = threading.Event()
    release_artifact = threading.Event()

    def run(command, **_kwargs):
        thread_name = threading.current_thread().name
        calls.append((thread_name, command))
        if thread_name == "artifact" and not artifact_entered.is_set():
            artifact_entered.set()
            release_artifact.wait(timeout=2.0)
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, False),
        runner=run,
    )
    artifact = threading.Thread(
        target=sync.record_artifact_change,
        args=("Update prompt", "project-prompts/demo--id.md"),
        name="artifact",
    )
    notes = threading.Thread(
        target=sync.record_change,
        args=("Update notes",),
        name="notes",
    )
    artifact.start()
    assert artifact_entered.wait(timeout=1.0)
    notes.start()
    time.sleep(0.05)
    assert not any(name == "notes" for name, _command in calls)
    release_artifact.set()
    artifact.join(timeout=2.0)
    notes.join(timeout=2.0)
    assert any(name == "notes" for name, _command in calls)


def test_separate_sync_instances_share_one_repository_lock(tmp_path):
    """CLI and resident-app sync objects cannot interleave Git transactions."""
    import threading
    import time

    first_entered = threading.Event()
    release_first = threading.Event()
    first_calls: list[list[str]] = []
    second_calls: list[list[str]] = []

    def first_runner(command, **_kwargs):
        first_calls.append(command)
        if not first_entered.is_set():
            first_entered.set()
            release_first.wait(timeout=2.0)
        return CompletedProcess(command, 0, stdout="", stderr="")

    def second_runner(command, **_kwargs):
        second_calls.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    config = NotesGitConfig("git", tmp_path, "owner/notes", True, False)
    first = NotesGitSync(config, runner=first_runner)
    second = NotesGitSync(config, runner=second_runner)
    first_thread = threading.Thread(target=first.record_change, args=("first",))
    second_thread = threading.Thread(target=second.record_change, args=("second",))

    first_thread.start()
    assert first_entered.wait(timeout=1.0)
    second_thread.start()
    time.sleep(0.05)
    assert second_calls == []

    release_first.set()
    first_thread.join(timeout=2.0)
    second_thread.join(timeout=2.0)
    assert first_calls
    assert second_calls


def test_agent_mutation_holds_document_lock_through_git_commit(tmp_path):
    """A resident writer cannot absorb an agent note before its own commit."""
    import threading
    import time

    repo = tmp_path / "repo"
    repo.mkdir()
    notes_path = tmp_path / "session-notes.json"
    commit_entered = threading.Event()
    release_commit = threading.Event()
    background_done = threading.Event()

    def agent_runner(command, **_kwargs):
        if not commit_entered.is_set():
            commit_entered.set()
            release_commit.wait(timeout=2.0)
        return CompletedProcess(command, 0, stdout="", stderr="")

    def background_runner(command, **_kwargs):
        return CompletedProcess(command, 0, stdout="", stderr="")

    config = NotesGitConfig("git", repo, "owner/notes", True, False)
    agent_store = NotesStore(
        notes_path,
        sync=NotesGitSync(config, runner=agent_runner),
    )
    background_store = NotesStore(
        notes_path,
        sync=NotesGitSync(config, runner=background_runner),
    )

    def agent_write():
        with agent_store.mutation_transaction():
            agent_store.add("agent task")

    def background_write():
        background_store.add("background summary")
        background_done.set()

    agent_thread = threading.Thread(target=agent_write)
    background_thread = threading.Thread(target=background_write)
    agent_thread.start()
    assert commit_entered.wait(timeout=1.0)
    background_thread.start()
    time.sleep(0.05)
    assert not background_done.is_set()
    in_flight = json.loads(notes_path.read_text(encoding="utf-8"))
    assert [note["text"] for note in in_flight["current_notes"]] == ["agent task"]

    release_commit.set()
    agent_thread.join(timeout=2.0)
    background_thread.join(timeout=2.0)
    assert background_done.is_set()
    assert set(NotesStore(notes_path).read_newest_first()) == {
        "agent task",
        "background summary",
    }


def test_corrupt_repo_is_refused_before_staging(tmp_path):
    """A bad HEAD must stop notes sync before it stages user note data."""
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        if command[:3] == ["git", "rev-parse", "--verify"]:
            return CompletedProcess(command, 128, stdout="", stderr="fatal: bad object HEAD\n")
        if command[:3] == ["git", "symbolic-ref", "--short"]:
            return CompletedProcess(command, 1, stdout="", stderr="fatal: bad ref\n")
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    assert sync.record_change("Update notes") is False
    assert not any(command[:2] == ["git", "add"] for command in calls)
    assert not any(command[:2] == ["git", "commit"] for command in calls)
    assert not any(command[:2] == ["git", "push"] for command in calls)


def test_corrupt_repo_fetches_upstream_before_commit_when_recoverable(tmp_path):
    """Missing local objects can be restored from the configured upstream."""
    calls: list[list[str]] = []
    health_checks = 0

    def run(command, **_kwargs):
        nonlocal health_checks
        calls.append(command)
        if command[:3] == ["git", "rev-parse", "--verify"]:
            health_checks += 1
            if health_checks == 1:
                return CompletedProcess(command, 128, stdout="", stderr="fatal: bad object HEAD\n")
            return CompletedProcess(command, 0, stdout="a16bca1\n", stderr="")
        if command[:3] == ["git", "fsck", "--connectivity-only"]:
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ["git", "symbolic-ref", "--short"]:
            return CompletedProcess(command, 0, stdout="main\n", stderr="")
        if command[:4] == ["git", "config", "--get", "branch.main.remote"]:
            return CompletedProcess(command, 0, stdout="origin\n", stderr="")
        if command[:4] == ["git", "config", "--get", "branch.main.merge"]:
            return CompletedProcess(command, 0, stdout="refs/heads/main\n", stderr="")
        if command[:2] == ["git", "fetch"]:
            return CompletedProcess(command, 0, stdout="", stderr="")
        if command[:4] == ["git", "diff", "--cached", "--quiet"]:
            return CompletedProcess(command, 1, stdout="", stderr="")
        if command[:3] == ["gh", "repo", "view"]:
            return CompletedProcess(command, 0, stdout="PRIVATE\n", stderr="")
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    assert sync.record_change("Update notes") is True
    assert [
        "git",
        "fetch",
        "--force",
        "origin",
        "+refs/heads/main:refs/remotes/origin/main",
    ] in calls
    assert ["git", "commit", "-m", "Update notes"] in calls
    assert ["git", "push", "--set-upstream", "origin", "HEAD"] in calls


def test_auto_push_requires_auto_commit(tmp_path):
    config_file = tmp_path / "notes-git.conf"
    config_file.write_text(
        f"mode=git\nrepo_dir={tmp_path}\nrepo_slug=owner/notes\n"
        "auto_commit=false\nauto_push=true\n",
        encoding="utf-8",
    )

    assert NotesGitConfig.load(config_file).auto_push is False


def test_batched_changes_land_in_one_commit_with_counted_message(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        output = "PRIVATE\n" if command[:3] == ["gh", "repo", "view"] else ""
        returncode = 1 if command[:4] == ["git", "diff", "--cached", "--quiet"] else 0
        return CompletedProcess(command, returncode, stdout=output, stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    sync.begin_batch()
    assert sync.record_change("Tag note project") is True
    assert sync.record_change("Tag note project") is True
    assert sync.record_change("Tag note project") is True
    # Nothing touches git while the sweep key is still held.
    assert calls == []
    assert sync.end_batch() is True

    commits = [c for c in calls if c[:2] == ["git", "commit"]]
    pushes = [c for c in calls if c[:2] == ["git", "push"]]
    assert len(commits) == 1
    assert len(pushes) == 1
    assert commits[0] == ["git", "commit", "-m", "Tag note project (x3)"]


def test_batched_single_change_keeps_plain_message(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        output = "PRIVATE\n" if command[:3] == ["gh", "repo", "view"] else ""
        returncode = 1 if command[:4] == ["git", "diff", "--cached", "--quiet"] else 0
        return CompletedProcess(command, returncode, stdout=output, stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    sync.begin_batch()
    assert sync.record_change("Tag note project") is True
    assert sync.end_batch() is True

    commits = [c for c in calls if c[:2] == ["git", "commit"]]
    assert commits == [["git", "commit", "-m", "Tag note project"]]


def test_empty_batch_commits_nothing(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        return CompletedProcess(command, 0, stdout="", stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    sync.begin_batch()
    assert sync.end_batch() is True
    # Ending again without a batch open is a safe no-op (reset paths).
    assert sync.end_batch() is True
    assert calls == []


def test_batch_combines_distinct_messages(tmp_path):
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        output = "PRIVATE\n" if command[:3] == ["gh", "repo", "view"] else ""
        returncode = 1 if command[:4] == ["git", "diff", "--cached", "--quiet"] else 0
        return CompletedProcess(command, returncode, stdout=output, stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, True),
        runner=run,
    )

    sync.begin_batch()
    sync.record_change("Tag note project")
    sync.record_change("Tag note project")
    sync.record_change("Set note priority")
    assert sync.end_batch() is True

    commits = [c for c in calls if c[:2] == ["git", "commit"]]
    assert commits == [
        ["git", "commit", "-m", "Tag note project (x2); Set note priority"]
    ]


def test_nested_batches_commit_once_when_outermost_closes(tmp_path):
    """A sweep batch inside the session batch flushes only at session end."""
    calls: list[list[str]] = []

    def run(command, **_kwargs):
        calls.append(command)
        output = "PRIVATE\n" if command[:3] == ["gh", "repo", "view"] else ""
        returncode = 1 if command[:4] == ["git", "diff", "--cached", "--quiet"] else 0
        return CompletedProcess(command, returncode, stdout=output, stderr="")

    sync = NotesGitSync(
        NotesGitConfig("git", tmp_path, "owner/notes", True, False),
        runner=run,
    )

    sync.begin_batch()  # notes UI opened
    assert sync.record_change("Edit note") is True
    sync.begin_batch()  # hold-to-sweep started inside the session
    assert sync.record_change("Tag note project") is True
    assert sync.record_change("Tag note project") is True
    assert sync.end_batch() is True  # sweep released: still no git activity
    assert calls == []
    assert sync.record_change("Set note priority") is True
    assert calls == []
    assert sync.end_batch() is True  # UI closed: everything in one commit

    commits = [c for c in calls if c[:2] == ["git", "commit"]]
    assert commits == [
        ["git", "commit", "-m", "Edit note; Tag note project (x2); Set note priority"]
    ]
