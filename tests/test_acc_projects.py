"""Shared ACC settings exercised through Phrase's public menus and launches."""
import json
import os
import sys
from pathlib import Path

import pytest
from evdev import ecodes

from src.notes import acc_projects
from src.notes.workspace_runtime import KBW_WORKSPACE_ENV
from src.repository_paths import ACC_OWNER, checkout_candidates
from tests.test_project_workspaces import _project_note_controller

ACC_SOURCE = Path(os.environ["ACC_PROJECTS_BACKEND"]) if os.environ.get("ACC_PROJECTS_BACKEND") else next(
    checkout / "scripts/acc_project_registry.py"
    for parent in Path(__file__).resolve().parents
    for checkout in checkout_candidates(parent / ACC_OWNER)
    if (checkout / "scripts/acc_project_registry.py").is_file())


@pytest.fixture
def shared_settings(tmp_path, monkeypatch):
    """Point Phrase at the current ACC backend and isolated configuration.

    Parameters: tmp_path - temporary directory; monkeypatch - environment fixture.
    Returns: the isolated ACC metadata file.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(ACC_SOURCE))
    monkeypatch.setenv("ACC_PROJECTS_FILE", str(tmp_path / "acc-projects.json"))
    acc_projects.backend.cache_clear()
    path = tmp_path / "acc-projects.json"
    print(path)
    return path


def test_inherited_labels(shared_settings, tmp_path):
    """Display the live fallback separately from explicit assignments.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    controller, overlay, store, project, target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    before = store.path.read_bytes()
    assert "W6 (default)" in controller._workspace_placement_labels(None)
    assert "W4" in controller._workspace_placement_labels(4)
    assert "default" not in controller._workspace_placement_labels(4)
    assert "W6 (default)" in controller._render_project_menu()
    shared_settings.write_text(json.dumps({"default_workspace": 8}))
    assert "W8 (default)" in controller._render_project_menu()
    assert store.path.read_bytes() == before
    print(None)


def test_inherited_launch(shared_settings, tmp_path):
    """Launch an unassigned project with the fallback desktop placement.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    controller, overlay, store, project, target = _project_note_controller(tmp_path)
    store.set_workspace_monitor(6, 2)
    store.set_workspace_tile(6, "right")
    entry = target.read_entries_sorted()[0]
    env = controller._workspace_env_for_entry(entry, {"EXISTING": "yes"})
    assert env[KBW_WORKSPACE_ENV] == "6"
    assert env["KBW_MONITOR"] == "2"
    assert env["KBW_TILE"] == "right"
    assert env["EXISTING"] == "yes"
    print(None)


def test_explicit_launch(shared_settings, tmp_path):
    """Retain explicit project placement above the inherited fallback.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    controller, overlay, store, project, target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    env = controller._workspace_env_for_entry(target.read_entries_sorted()[0], None)
    assert env[KBW_WORKSPACE_ENV] == "4"
    print(None)


def test_unassigned_fresh_launch(shared_settings, monkeypatch):
    """Use the fallback for plain agent sends.

    Parameters: shared_settings - isolated settings; monkeypatch - dependency fixture.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} monkeypatch={monkeypatch}")
    from src.hotkey.notes_agent_launch import _default_agent_launcher
    captured = []
    monkeypatch.setattr("src.hotkey.notes_agent_launch.launch_terminal_window", lambda *args, **kwargs: captured.append(kwargs) or True)
    _default_agent_launcher(["cca", "ship it"], "/projects/web")
    assert captured[0]["workspace"] == 6
    print(None)


def test_shared_workspace_roundtrip(shared_settings, tmp_path):
    """Share terminal and menu workspace edits without rewriting notes on read.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    controller, overlay, store, project, target = _project_note_controller(tmp_path)
    store.set_project_path(project.id, str(tmp_path / "web"))
    store.set_project_workspace(project.id, 2)
    before = store.path.read_bytes()
    legacy = [{**project.as_dict(), "path": str(tmp_path / "web"), "workspace": 2}]
    shared = acc_projects.backend()
    shared.save_workspace(str(tmp_path / "web"), 3)
    assert store.read_projects()[0].workspace == 3
    assert store.path.read_bytes() == before
    controller._projects = store.read_projects()
    assert "W3" in controller._render_project_menu()
    env = controller._workspace_env_for_entry(target.read_entries_sorted()[0], None)
    assert env[KBW_WORKSPACE_ENV] == "3"
    updated = store.set_project_workspace(project.id, 4)
    assert updated.workspace == 4
    assert shared.project_rows(legacy)[0]["workspace"] == 4
    store.set_project_workspace(project.id, None)
    assert shared.project_rows(legacy)[0].get("workspace") is None
    print(None)


def test_catalog_shared_with_phrase(shared_settings, tmp_path):
    """Keep existing project operations connected to the shared catalog.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    from src.notes.notes_store import NotesStore
    store = NotesStore(tmp_path / "notes.json")
    first = store.add_project("First", (1, 2, 3), label="ONE")
    assert first is not None
    shared = acc_projects.backend()
    rows = shared.project_rows([])
    assert rows[0]["id"] == first.id
    shared_settings.write_text(json.dumps({**json.loads(shared_settings.read_text()), "projects": [{**rows[0], "future": {"keep": True}}, {"id": "external", "name": "External", "color": [4, 5, 6], "path": str(tmp_path / "external") }]}))
    before = store.path.read_bytes()
    assert [p.id for p in store.read_projects()] == [first.id, "external"]
    assert store.path.read_bytes() == before
    updated = store.update_project(first.id, name="Renamed", color=(7, 8, 9), label="NEW")
    assert updated.name == "Renamed"
    rows = shared.project_rows([])
    assert rows[0]["name"] == "Renamed"
    assert rows[0]["future"] == {"keep": True}
    assert rows[1]["id"] == "external"
    # Existing reordering and deletion retain their public semantics.
    assert store.move_project("external", -1) is not None
    assert [row["id"] for row in shared.project_rows([])] == ["external", first.id]
    assert store.remove_project("external") is True
    assert [row["id"] for row in shared.project_rows([])] == [first.id]
    print(None)


def test_external_catalog_edit_during_note_write(shared_settings, tmp_path):
    """Keep a newer shared project edit when an unrelated note is written.

    Parameters: shared_settings - metadata file; tmp_path - temporary notes directory.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    from src.notes.notes_store import NotesStore
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("Original", (1, 2, 3))
    document = store._read_document()
    shared = acc_projects.backend()
    rows = shared.project_rows([])
    shared.merge_projects(rows, [{**rows[0], "name": "New name"}], legacy=rows, source=str(store.path))
    store._write_document(document)
    assert store.read_projects()[0].name == "New name"
    assert store.read_projects()[0].id == project.id
    print(None)


def test_unrelated_notes_catalog_stays_local(shared_settings, tmp_path):
    """Keep an exported notes document's independent project metadata local.

    Parameters: shared_settings - metadata file; tmp_path - notes document parent.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    from src.notes.notes_store import NotesStore
    main = NotesStore(tmp_path / "notes.json")
    original = main.add_project("Main", (1, 2, 3))
    exported = NotesStore(tmp_path / "export.json")
    other = exported.add_project("Exported", (4, 5, 6))
    assert [p.id for p in exported.read_projects()] == [other.id]
    assert [p.id for p in main.read_projects()] == [original.id]
    assert [row["id"] for row in acc_projects.backend().project_rows([])] == [original.id]
    print(None)


def test_legacy_additions_survive_and_deleted_ids_stay_deleted(shared_settings, tmp_path):
    """Preserve older checkout additions without reviving explicitly removed ids.

    Parameters: shared_settings - shared metadata; tmp_path - temporary notes document parent.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path}")
    from src.notes.notes_store import NotesStore
    store = NotesStore(tmp_path / "notes.json")
    original = store.add_project("Original", (1, 2, 3))
    document = json.loads(store.path.read_text())
    older = {"id": "older-checkout", "name": "Older", "color": [4, 5, 6], "future": "preserved"}
    document["projects"].append(older)
    store.path.write_text(json.dumps(document))
    assert [p.id for p in store.read_projects()] == [original.id, "older-checkout"]
    assert store.remove_project("older-checkout") is True
    store.path.write_text(json.dumps(document))
    assert [p.id for p in store.read_projects()] == [original.id]
    print(None)


def test_launch_trace_redacts_credentials(shared_settings, tmp_path, capsys):
    """Preserve child credentials while hiding them from diagnostic prints.

    Parameters: shared_settings - metadata file; tmp_path - fixture directory; capsys - captured output.
    Returns: None.
    """
    print(f"shared_settings={shared_settings} tmp_path={tmp_path} capsys={capsys}")
    controller, overlay, store, project, target = _project_note_controller(tmp_path)
    env = controller._workspace_env_for_entry(target.read_entries_sorted()[0], {"OPENROUTER_API_KEY": "credential-sentinel"})
    assert env["OPENROUTER_API_KEY"] == "credential-sentinel"
    captured = capsys.readouterr()
    assert "credential-sentinel" not in captured.out + captured.err
    print(None)


def test_backend_loads_real_registry_without_sibling_sys_path(tmp_path, monkeypatch):
    """Load the real ACC registry and its sibling without changing sys.path.

    Parameters: tmp_path - isolated metadata/native directory; monkeypatch - environment and import fixture.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch}")
    assert ACC_SOURCE.is_file()
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(ACC_SOURCE))
    monkeypatch.setenv("ACC_PROJECTS_FILE", str(tmp_path / "acc-projects.json"))
    blocked = {ACC_SOURCE.parent.resolve(), Path("/home/mk/.local/bin")}
    monkeypatch.setattr(
        sys, "path",
        [entry for entry in sys.path if Path(entry or ".").resolve() not in blocked],
    )
    for name in ("phrase_acc_project_registry", "acc_native"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    before = list(sys.path)
    acc_projects.backend.cache_clear()
    try:
        module = acc_projects.backend()
        assert Path(module.__file__).resolve() == ACC_SOURCE.resolve()
        assert Path(module.acc_native.__file__).resolve() == ACC_SOURCE.parent / "acc_native.py"
        native = tmp_path / "libacc_tools.so"
        native.symlink_to(ACC_SOURCE.parent.parent / "target/release/libacc_tools.so")
        monkeypatch.setattr(module.acc_native, "LIBRARY", str(native))
        module.acc_native._library.cache_clear()
        assert module.acc_native.library_path() == native
    finally:
        acc_projects.backend.cache_clear()
    assert sys.path == before
    print(None)


@pytest.mark.parametrize("parent_present", [False, True])
def test_backend_restores_sys_path_after_exec_error(tmp_path, monkeypatch, parent_present):
    """Propagate exec errors and remove only the temporary parent entry.

    Parameters: tmp_path - isolated module directory; monkeypatch - environment and import fixture;
        parent_present - whether the sibling already has a later sys.path entry.
    Returns: None.
    """
    print(f"tmp_path={tmp_path} monkeypatch={monkeypatch} parent_present={parent_present}")
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    registry = scripts / "acc_project_registry.py"
    registry.write_text("import acc_native\nraise RuntimeError('loader-sentinel')\n")
    (scripts / "acc_native.py").write_text("VALUE = 1\n")
    monkeypatch.setenv("ACC_PROJECTS_BACKEND", str(registry))
    monkeypatch.setenv("ACC_PROJECTS_FILE", str(tmp_path / "acc-projects.json"))
    blocked = {scripts.resolve(), Path("/home/mk/.local/bin")}
    monkeypatch.setattr(
        sys, "path",
        [entry for entry in sys.path if Path(entry or ".").resolve() not in blocked],
    )
    if parent_present:
        sys.path.append(str(scripts))
    for name in ("phrase_acc_project_registry", "acc_native"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    before = list(sys.path)
    acc_projects.backend.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="loader-sentinel"):
            acc_projects.backend()
    finally:
        acc_projects.backend.cache_clear()
    assert sys.path == before
    print(None)
