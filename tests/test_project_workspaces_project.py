"""Tests for test_project_workspaces: project scenarios (moved from tests/test_project_workspaces.py)."""
from __future__ import annotations

from tests.test_project_workspaces_support import *  # noqa: F401,F403
from tests.test_project_workspaces_support import _FakeDesktop, _XDOTOOL, _controller, _default_agent_launcher, _event, _project_note_controller  # noqa: F401



def test_project_workspace_is_optional_and_persists(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("web", (10, 20, 30))
    assert project is not None
    assert project.workspace is None

    updated = store.set_project_workspace(project.id, 4)

    assert updated is not None
    assert updated.workspace == 4
    assert store.read_projects()[0].workspace == 4
    assert store.read_projects()[0].as_dict()["workspace"] == 4




def test_project_workspace_rejects_values_outside_one_to_ten(tmp_path):
    store = NotesStore(tmp_path / "notes.json")
    project = store.add_project("web", (10, 20, 30))
    assert project is not None

    for workspace in (0, 11, "4"):
        try:
            store.set_project_workspace(project.id, workspace)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"workspace {workspace!r} should be rejected")




def test_project_menu_binds_workspace_with_left_modifier_chord(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_4),
        shift_down={ecodes.KEY_LEFTSHIFT},
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    assert store.read_projects()[0].workspace == 4
    assert "W4" in overlay.last_update()




def test_project_menu_binds_workspace_monitor_for_project_workspace(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_2),
        shift_down=set(),
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    placement = store.read_workspace_placement(4)
    assert placement.monitor == 2
    assert "M2" in overlay.last_update()




def test_project_menu_binds_workspace_tile_for_project_workspace(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_workspace(project.id, 4)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_R),
        shift_down=set(),
        ctrl_down=True,
        alt_down=True,
        left_alt_down=True,
        right_ctrl_down=False,
    )

    placement = store.read_workspace_placement(4)
    assert placement.tile == "right"
    assert "TILE-RIGHT" in overlay.last_update()




def test_project_menu_binds_workspace_one_with_right_control(tmp_path):
    controller, _overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    controller.handle(
        _event(ecodes.KEY_1),
        shift_down=set(),
        ctrl_down=True,
        alt_down=False,
        left_alt_down=False,
        right_ctrl_down=True,
    )

    assert store.read_projects()[0].workspace == 1




def test_project_menu_v_toggles_vibe_mode_and_tags_name(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert store.read_projects()[0].vibe is False
    assert "VIBE MODE" not in overlay.last_update()

    controller.handle(_event(ecodes.KEY_V), shift_down=set())

    assert store.read_projects()[0].vibe is True
    assert "VIBE MODE" in overlay.last_update()

    controller.handle(_event(ecodes.KEY_V), shift_down=set())
    assert store.read_projects()[0].vibe is False
    assert "VIBE MODE" not in overlay.last_update()




def test_project_menu_vibe_tag_survives_reopen(tmp_path):
    controller, overlay, store, project, _target = _project_note_controller(tmp_path)
    store.set_project_vibe(project.id, True)
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    assert "VIBE MODE" in overlay.last_update()
    controller.handle(_event(ecodes.KEY_ESC), shift_down=set())
    controller.handle(_event(ecodes.KEY_P), shift_down=set())
    assert "VIBE MODE" in overlay.last_update()




def test_project_rows_show_the_default_main_monitor_in_red(tmp_path):
    """Every project advertises where its terminals open, even unconfigured."""
    controller, overlay, _store, _project, _target = _project_note_controller(
        tmp_path
    )
    controller.open_for_trigger(ecodes.KEY_DOWN)
    controller.handle(_event(ecodes.KEY_P), shift_down=set())

    rendered = overlay.last_update()
    # 1 is the fixture-pinned main monitor; the red run marks it as the
    # automatic default rather than a monitor the user assigned.
    assert f"{RED_FG_MARKER}M1{RED_FG_END}" in rendered
