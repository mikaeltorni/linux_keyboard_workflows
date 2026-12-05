"""Project CX defaults preserve shared metadata and feed the existing launch path."""
import json

import pytest
from evdev import ecodes

from src.notes.notes_store import NotesStore
from src.overlay.notes_display import notes_overlay_markup
from tests.test_notes_mode import _event, _repo_controller


def test_project_cx_roundtrip_preserves_unknown_fields(tmp_path):
    path = tmp_path / "notes.json"
    store = NotesStore(path)
    project = store.add_project("web", (10, 20, 30))
    document = json.loads(path.read_text())
    document["version"] = 987
    document["future"] = {"keep": True}
    document["projects"][0]["future"] = ["keep"]
    path.write_text(json.dumps(document))
    assert store.set_project_codex_instance(project.id, 2).agent_codex_instance == 2
    store.update_project(project.id, name="renamed", color=(30, 20, 10))
    assert store.read_projects()[0].agent_codex_instance == 2
    assert store.set_project_codex_instance(project.id, None).agent_codex_instance is None
    result = json.loads(path.read_text())
    assert result["version"] == 987
    assert result["future"] == {"keep": True}
    assert result["projects"][0]["future"] == ["keep"]
    assert "agent_codex_instance" not in result["projects"][0]


@pytest.mark.parametrize("value", [0, -1, True, "2"])
def test_project_cx_rejects_invalid_assignment(tmp_path, value):
    store = NotesStore(tmp_path / "notes.json")
    with pytest.raises(ValueError):
        store.set_project_codex_instance("missing", value)


@pytest.mark.parametrize("override, expected", [(None, 2), (1, 1)])
def test_project_cx_inherited_badge_and_launch(tmp_path, override, expected):
    controller, overlay, store, launcher, root = _repo_controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_path(project.id, str(root / "web"))
    store.set_project_codex_instance(project.id, 2)
    store.add("ship it", project=project.id, agent_harness="ca", agent_model="gpt-6-astra")
    entry = store.read_entries_sorted()[0]
    if override:
        store.update_agent_codex_instance_by_id(entry.id, override)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    plain, _ = notes_overlay_markup(overlay.last_update())
    assert f"CX{expected}" in plain
    assert "CX2" in notes_overlay_markup(controller._render_project_menu())[0]
    controller.handle(_event(ecodes.KEY_ENTER), shift_down=set())
    assert launcher.call_args.args[2]["ACC_CODEX_INSTANCE"] == str(expected)


def test_project_cx_hidden_for_other_harness(tmp_path):
    controller, overlay, store, _, _ = _repo_controller(tmp_path)
    project = store.add_project("web", (10, 20, 30))
    store.set_project_codex_instance(project.id, 2)
    store.add("other", project=project.id, agent_harness="oa", agent_model="stealth/ox-alpha")
    controller.open_for_trigger(ecodes.KEY_DOWN)
    assert "CX2" not in notes_overlay_markup(overlay.last_update())[0]
