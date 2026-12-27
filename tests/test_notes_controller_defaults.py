"""Reset controller state without opening a desktop or a notes store."""

from types import SimpleNamespace
from src.hotkey import notes_mode_state as state


def test_controller_resets_keep_independent_editors_and_persisted_options():
    """Recreate mutable defaults without sharing them across controllers.
    Parameters: none.
    Returns: None.
    """
    print("parameters=none")
    controllers = []
    for enabled in (True, False):
        item = SimpleNamespace(
            _read_persisted_chronotype_sort=lambda: enabled,
            _read_persisted_bench_reveal=lambda: enabled,
            _load_persisted_workspace_filter_modes=lambda: {3: enabled},
        )
        state.init_background_job_state(item)
        state.init_interaction_state(item)
        state.init_clone_transfer_state(item)
        state.init_agent_catalog_state(item)
        assert item._chronotype_sort is enabled
        assert item.bench_revealed is enabled
        assert item._workspace_filter_modes == {3: enabled}
        assert item._external_edit_result is state._EXTERNAL_EDIT_PENDING
        assert item._project_color == item._tag_color and item._project_color is not item._tag_color
        assert item._agent_stage == "cli" and item._repo_return == "project"
        assert item._filter_draft == {category: set() for category in state.FILTER_CATEGORIES}
        controllers.append(item)
    first, second = controllers
    for field in ("_clone_lock", "_goal_refinement_lock", "_editor", "_project_name_editor",
                  "_agent_presets", "_clone_rows", "_filter_draft", "_marked_ids"):
        assert getattr(first, field) is not getattr(second, field), field
    first._clone_rows.append("old")
    state.init_clone_transfer_state(first)
    assert first._clone_rows == [] and second._clone_rows == []
    print(None)
