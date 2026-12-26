"""Tests for project-scoped and global saved terminal commands."""

from __future__ import annotations

import json

from src.saved_command_store import SavedCommandStore


def test_project_search_includes_only_current_project_and_global_commands(tmp_path):
    """A project view must never leak commands saved for another project."""
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    store.save("npx run dev", scope="project", project_path="/projects/web", now=10)
    store.save("npx test", scope="project", project_path="/projects/api", now=20)
    store.save("npx --version", scope="global", now=30)

    results = store.search("npx", project_path="/projects/web")

    assert [entry.command for entry in results] == ["npx --version", "npx run dev"]


def test_saved_commands_are_ranked_by_last_use_then_newest_save(tmp_path):
    """The suggestion list prioritizes recently selected commands."""
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    store.save("npm run old", scope="project", project_path="/project", now=10)
    store.save("npm run new", scope="project", project_path="/project", now=20)
    store.record_use("npm run old", scope="project", project_path="/project", now=40)

    results = store.search("npm", project_path="/project")

    assert [entry.command for entry in results] == ["npm run old", "npm run new"]
    assert results[0].last_used_at == 40


def test_save_replaces_the_same_command_without_duplicate_entries(tmp_path):
    """Saving a command twice updates its timestamp instead of duplicating it."""
    store = SavedCommandStore(tmp_path / "saved_commands.json")
    store.save("npx run dev", scope="project", project_path="/project", now=10)
    store.save("npx run dev", scope="project", project_path="/project", now=20)

    reloaded = SavedCommandStore(tmp_path / "saved_commands.json")
    results = reloaded.search("", project_path="/project")

    assert len(results) == 1
    assert results[0].saved_at == 20


def test_corrupt_saved_command_file_fails_open(tmp_path):
    """A malformed runtime file must not prevent later saves."""
    path = tmp_path / "saved_commands.json"
    path.write_text("not json", encoding="utf-8")
    store = SavedCommandStore(path)

    store.save("pytest", scope="global", now=10)

    assert [entry.command for entry in store.search("", project_path="/project")] == ["pytest"]


def test_scoped_refresh_preserves_usage_and_rejects_invalid_entries(tmp_path, monkeypatch):
    """Check normalized scope, Unicode matching and rejected writes across reloads.
    Parameters: tmp_path - isolated command files; monkeypatch - project variable fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={type(monkeypatch).__name__}")
    monkeypatch.setenv("SAVED_TEST_ROOT", str(tmp_path))
    path = tmp_path / "nested" / "commands.json"
    store = SavedCommandStore(path)
    store.save("   ", scope="global", now=1)
    store.save("ignored", scope="unknown", now=2)
    store.save("ignored", scope="project", project_path=" ", now=3)
    store.record_use("missing", scope="global", now=4)
    assert not path.exists()
    store.save("  echo Straße ", scope="project", project_path="$SAVED_TEST_ROOT/app", now=5)
    store.save("echo Straße", scope="global", project_path="/ignored", now=6)
    store.record_use("echo Straße", scope="project", project_path=str(tmp_path / "app"), now=7)
    store.save("echo Straße", scope="project", project_path="$SAVED_TEST_ROOT/app/.", now=8)
    reloaded = SavedCommandStore(path)
    matches = reloaded.search("STRASSE", project_path=str(tmp_path / "app"))
    assert [(row.scope, row.saved_at, row.last_used_at) for row in matches] == [
        ("project", 8, 7), ("global", 6, None)
    ]
    assert [row.command for row in reloaded.search("", project_path=None)] == ["echo Straße"]
    print(None)


def test_load_ignores_invalid_rows_and_irrelevant_global_paths(tmp_path, monkeypatch):
    """Load valid rows independently and discard a global row's unused path.
    Parameters: tmp_path - isolated command file; monkeypatch - project variable fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={type(monkeypatch).__name__}")
    monkeypatch.setenv("SAVED_TEST_ROOT", str(tmp_path))
    path = tmp_path / "commands.json"
    path.write_text(json.dumps({"commands": [
        None,
        {"command": 7, "scope": "global", "saved_at": 1},
        {"command": " ", "scope": "global", "saved_at": 1},
        {"command": "bad scope", "scope": "other", "saved_at": 1},
        {"command": "missing project", "scope": "project", "saved_at": 1},
        {"command": "bad timestamp", "scope": "global", "saved_at": "1"},
        {"command": " global ", "scope": "global", "project_path": 42, "saved_at": 2},
        {"command": " project ", "scope": "project", "project_path": "$SAVED_TEST_ROOT/app",
         "saved_at": 3, "last_used_at": 4},
    ]}), encoding="utf-8")

    results = SavedCommandStore(path).search("", project_path=str(tmp_path / "app"))

    assert [(row.command, row.scope, row.saved_at, row.last_used_at) for row in results] == [
        ("project", "project", 3, 4), ("global", "global", 2, None)
    ]
    print(None)
