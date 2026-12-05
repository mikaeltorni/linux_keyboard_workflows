"""Tests for project-scoped and global saved terminal commands."""

from __future__ import annotations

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
