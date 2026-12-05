"""Regression checks for the persisted Notes project registry limit."""

from src.notes.notes_store import MAX_PROJECTS, NotesStore


def test_project_registry_loads_fifty_entries_with_vibe_metadata(tmp_path):
    """The configured project limit is writable, readable, and enforced."""
    assert MAX_PROJECTS == 50

    notes_file = tmp_path / "notes.json"
    store = NotesStore(path=notes_file, collection="in_progress_notes")
    projects = [
        store.add_project(f"Project {index}", (index, index, index))
        for index in range(MAX_PROJECTS)
    ]

    assert all(project is not None for project in projects)
    assert store.set_project_vibe(projects[-1].id, True).vibe

    reloaded = NotesStore(path=notes_file, collection="in_progress_notes")
    loaded_projects = reloaded.read_projects()
    assert len(loaded_projects) == MAX_PROJECTS
    assert loaded_projects[-1].name == "Project 49"
    assert loaded_projects[-1].vibe is True
    assert reloaded.add_project("Overflow", (1, 2, 3)) is None
