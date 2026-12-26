"""Tests for private Git-backed notes storage."""

from __future__ import annotations

import json
import subprocess


from src.notes.git_sync import (
    NotesGitConfig,
    NotesGitSync,
)
from tests.notes_documents import merge_into


def test_merge_is_additive_and_preserves_opaque_metadata():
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

    assert merge_into(target, source) is True
    assert target["version"] == 7
    assert target["future_state"] == {"local": True, "remote": True}
    assert target["current_notes"][0]["priority"] == "high"
    assert target["current_notes"][0]["remote_only"] is True
    assert [note["id"] for note in target["current_notes"]] == ["same", "remote"]
    assert target["unknown_remote"] == {"kept": "yes"}
    assert [project["name"] for project in target["projects"]] == ["Alpha", "Beta"]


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

    assert merge_into(target, source) is True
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

    assert merge_into(target, source) is True
    merged = target["current_notes"][0]
    assert merged["priority"] == "high"
    assert merged["project"] == "p2"
    assert merged["deadline"] == "2026-08-01"
    assert len(target["current_notes"]) == 1


def test_merge_does_not_resurrect_notes_moved_to_done():
    target = {"version": 5, "current_notes": [], "used_notes": [], "done_notes": [_note("finished")], "projects": []}
    source = {"version": 5, "current_notes": [_note("finished")], "used_notes": [], "done_notes": [], "projects": []}

    assert merge_into(target, source) is False
    assert target["current_notes"] == []
    assert [note["text"] for note in target["done_notes"]] == ["finished"]


def test_missing_config_uses_local_fallback(tmp_path):
    config = NotesGitConfig.load(tmp_path / "missing.conf")

    assert config.notes_path(tmp_path / "notes.json") == tmp_path / "notes.json"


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


def test_auto_push_requires_auto_commit(tmp_path):
    config_file = tmp_path / "notes-git.conf"
    config_file.write_text(
        f"mode=git\nrepo_dir={tmp_path}\nrepo_slug=owner/notes\n"
        "auto_commit=false\nauto_push=true\n",
        encoding="utf-8",
    )

    assert NotesGitConfig.load(config_file).auto_push is False
