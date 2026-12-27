//! Reset transient controller state in the original teardown order.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyDict, PyList, PySet, PyTuple},
};

/// Invalidate one generation of outstanding work.
/// Parameters: c - controller; name - generation field.
/// Returns: None.
fn invalidate(c: &Obj, name: &str) -> PyResult<()> {
    trace!("c=<notes> name={name}");
    c.setattr(name, c.getattr(name)?.add(1)?)?;
    trace!("result=()");
    Ok(())
}

/// Clear the overview while its controller lock is held.
/// Parameters: c - controller.
/// Returns: None.
fn overview(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_unpushed_overview_rows", PyTuple::empty(c.py()))?;
    c.setattr("_unpushed_overview_page", 0)?;
    invalidate(c, "_unpushed_overview_generation")?;
    c.setattr("_unpushed_overview_loading", false)?;
    c.setattr("_unpushed_overview_ready", false)?;
    trace!("result=()");
    Ok(())
}

/// Clear list state and cancel queued repaints.
/// Parameters: c - controller.
/// Returns: None.
fn browse(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("active", false)?;
    c.call_method0("_cancel_browse_git_repaint")?;
    c.setattr("mode", "view")?;
    c.setattr("list_kind", "active")?;
    c.setattr("notes", PyList::empty(c.py()))?;
    c.setattr("entries", PyList::empty(c.py()))?;
    c.setattr("in_progress_entries", PyList::empty(c.py()))?;
    c.setattr("scheduled_entries", PyList::empty(c.py()))?;
    c.setattr("blocked_entries", PyList::empty(c.py()))?;
    c.setattr("_project_completion_cache", c.py().None())?;
    c.setattr("_project_completion_file_token", c.py().None())?;
    c.setattr("_chain_pick", c.py().None())?;
    c.setattr("cursor", 0)?;
    c.setattr("revealed", 0)?;
    c.setattr("expanded", false)?;
    c.setattr("multiline_expanded", false)?;
    c.setattr("_external_edit_in_progress", false)?;
    c.setattr("_external_edit_suspended_browse", false)?;
    c.setattr("_return_paginated", false)?;
    c.setattr("_draft_pending", false)?;
    trace!("result=()");
    Ok(())
}

/// Clear compose fields and discard only unparked draft images.
/// Parameters: c - controller.
/// Returns: None.
fn draft(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_editing_store", c.py().None())?;
    c.setattr("_editing_index", c.py().None())?;
    c.setattr("_editing_note_id", c.py().None())?;
    c.getattr("_editor")?.call_method1("reset", ("",))?;
    c.setattr("_compose_priority", c.py().None())?;
    c.setattr("_compose_pinned", false)?;
    c.setattr("_deadline_value", c.py().None())?;
    c.setattr("_deadline_field", 0)?;
    c.setattr("_notify_before_value", c.py().None())?;
    c.setattr("_notify_before_field", 0)?;
    c.setattr("_event_value", c.py().None())?;
    c.setattr("_event_field", 0)?;
    c.setattr("_date_editor_popup", c.py().None())?;
    c.setattr("_compose_time_focus", c.py().None())?;
    c.setattr("_schedule_value", c.py().None())?;
    c.setattr("_schedule_field", 0)?;
    c.setattr("_compose_notify", true)?;
    let images = c.getattr("_compose_images")?;
    if images.is_truthy()? && !c.getattr("_suspending")?.is_truthy()? {
        c.getattr("image_manager")?
            .call_method1("discard_draft_images", (images,))?;
    }
    c.setattr("_compose_images", PyList::empty(c.py()))?;
    c.setattr("_compose_project", c.py().None())?;
    c.setattr("_compose_agent_harness", c.py().None())?;
    c.setattr("_compose_agent_model", c.py().None())?;
    c.setattr("_compose_agent_effort", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Restore project, tag and group menus.
/// Parameters: c - controller; api - notes facade.
/// Returns: None.
fn menus(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade>");
    c.setattr("_projects", PyList::empty(c.py()))?;
    c.setattr("_project_cursor", 0)?;
    c.setattr("_project_return", "view")?;
    c.setattr("_project_config_id", c.py().None())?;
    c.getattr("_project_name_editor")?
        .call_method1("reset", ("",))?;
    c.getattr("_project_label_editor")?
        .call_method1("reset", ("",))?;
    c.setattr(
        "_project_color",
        c.py()
            .import("builtins")?
            .getattr("list")?
            .call1((api.getattr("_PROJECT_DEFAULT_COLOR")?,))?,
    )?;
    c.setattr("_project_field", 0)?;
    c.setattr("_project_rename_id", c.py().None())?;
    c.getattr("_project_rename_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("_project_rename_status", "")?;
    c.setattr("_filter_cursor", 0)?;
    let filters = PyDict::new(c.py());
    for category in api.getattr("FILTER_CATEGORIES")?.try_iter()? {
        filters.set_item(category?, PySet::empty(c.py())?)?;
    }
    c.setattr("_filter_draft", filters)?;
    c.setattr("_tags", PyList::empty(c.py()))?;
    c.setattr("_tag_cursor", 0)?;
    c.setattr("_tag_return", "view")?;
    c.setattr("_tag_target_note_id", c.py().None())?;
    c.setattr("_tag_config_id", c.py().None())?;
    c.getattr("_tag_name_editor")?
        .call_method1("reset", ("",))?;
    c.setattr(
        "_tag_color",
        c.py()
            .import("builtins")?
            .getattr("list")?
            .call1((api.getattr("_PROJECT_DEFAULT_COLOR")?,))?,
    )?;
    c.setattr("_tag_field", 0)?;
    c.setattr("_filter_category", 0)?;
    c.setattr("_groups", PyList::empty(c.py()))?;
    c.setattr("_group_cursor", 0)?;
    c.setattr("_group_members_id", c.py().None())?;
    c.setattr("_group_member_cursor", 0)?;
    c.setattr("_group_config_id", c.py().None())?;
    c.getattr("_group_name_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("_compose_tags", PyList::empty(c.py()))?;
    c.setattr("_marked_ids", PySet::empty(c.py())?)?;
    c.setattr("_shift_select_anchor", c.py().None())?;
    c.setattr("_shift_range_ids", PySet::empty(c.py())?)?;
    c.setattr("_agent_multi_ids", PyList::empty(c.py()))?;
    c.call_method0("_clear_handoff_state")?;
    c.call_method0("_clear_browse_move_hold_state")?;
    c.setattr("_compose_daily", false)?;
    c.setattr("_compose_night_mode", false)?;
    c.setattr("_compose_cannot_one_agent", false)?;
    c.setattr("_todo_quick", false)?;
    c.setattr("_daily_entries", PyList::empty(c.py()))?;
    trace!("result=()");
    Ok(())
}

/// Cancel pending actions and invalidate the Git overview.
/// Parameters: c - controller.
/// Returns: None.
fn pending(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_pending_delete", c.py().None())?;
    c.setattr("_pending_project_delete", c.py().None())?;
    c.getattr("_project_delete_name_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("_pending_project_merge", c.py().None())?;
    c.setattr("_pending_paste", c.py().None())?;
    c.setattr("_pending_prompt_copy", c.py().None())?;
    c.setattr("_pending_agent_untagged", c.py().None())?;
    c.setattr("_pending_cannot_one_agent", c.py().None())?;
    c.setattr("_cannot_one_agent_bypass", false)?;
    c.setattr("_pending_unpushed_push", c.py().None())?;
    c.setattr("_unpushed_push_candidates", PyTuple::empty(c.py()))?;
    c.setattr("_unpushed_push_cursor", 0)?;
    c.setattr("_unpushed_private_only_push_menu", false)?;
    let lock = c.getattr("_unpushed_overview_lock")?;
    lock.call_method0("acquire")?;
    let outcome = overview(c);
    lock.call_method0("release")?;
    outcome?;
    c.setattr("_unpushed_push_reviewed_path", c.py().None())?;
    c.getattr("_unpushed_push_reviewed_paths")?
        .call_method0("clear")?;
    c.setattr("_merge_conflict_results", PyList::empty(c.py()))?;
    c.setattr("_merge_instance_picker", c.py().None())?;
    c.setattr("_codex_instance_picker", c.py().None())?;
    c.setattr("_pending_push_result", c.py().None())?;
    c.setattr("_pending_reset_warning", c.py().None())?;
    c.call_method0("_hide_confirm_popup")?;
    trace!("result=()");
    Ok(())
}

/// Drop agent settings and outstanding refinement requests.
/// Parameters: c - controller.
/// Returns: None.
fn agents(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_agent_config_store", c.py().None())?;
    c.setattr("_agent_config_index", c.py().None())?;
    c.setattr("_agent_config_id", c.py().None())?;
    c.setattr("_agent_config_note", c.py().None())?;
    c.setattr("_agent_config_path", c.py().None())?;
    c.setattr("_agent_config_extra_env", PyDict::new(c.py()))?;
    c.setattr("_agent_presets", PyList::empty(c.py()))?;
    c.setattr("_agent_preset_cursor", 0)?;
    c.setattr("_agent_preset_mode", false)?;
    c.setattr("_agent_preset_edit_id", c.py().None())?;
    c.setattr("_goal_refinement_targets", PyTuple::empty(c.py()))?;
    c.setattr("_task_split_target", c.py().None())?;
    c.setattr("_task_split_result", c.py().None())?;
    invalidate(c, "_task_split_request_id")?;
    invalidate(c, "_goal_refinement_request_id")?;
    c.setattr("_goal_refinement_running", false)?;
    c.setattr("_goal_refinement_applying", false)?;
    c.setattr("_task_split_applying", false)?;
    c.getattr("_task_split_prompt_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("_backlog_review_active", false)?;
    c.setattr("_backlog_review_entries", PyTuple::empty(c.py()))?;
    c.setattr("_backlog_review_ids", PyTuple::empty(c.py()))?;
    c.setattr("_backlog_review_index", 0)?;
    c.getattr("_backlog_review_unavailable_ids")?
        .call_method0("clear")?;
    c.setattr("_goal_refinement_stores", PyDict::new(c.py()))?;
    c.setattr("_goal_questions", PyTuple::empty(c.py()))?;
    c.getattr("_goal_answer_editor")?
        .call_method1("reset", ("",))?;
    c.setattr("_goal_accept_enter_held", false)?;
    trace!("result=()");
    Ok(())
}

/// Hide overlays before flushing the store asynchronously.
/// Parameters: c - controller; api - notes facade.
/// Returns: None.
fn close(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<facade>");
    c.setattr("_search_query", "")?;
    c.setattr("_search_caret", 0)?;
    c.call_method0("_clear_sweep")?;
    c.call_method0("_hide_daily_box")?;
    c.setattr("_event_timeline_text", "")?;
    c.setattr("_event_timeline_items", 0)?;
    c.setattr(
        "_timeline_direction",
        api.getattr("TIMELINE_DEFAULT_DIRECTION")?,
    )?;
    c.setattr("_timeline_hours", api.getattr("TIMELINE_DEFAULT_HOURS")?)?;
    c.setattr("_timeline_user_cycled", false)?;
    c.call_method0("_suppress_browse_overlay")?;
    c.getattr("overlay")?
        .call_method1("set_color", (c.py().None(),))?;
    c.getattr("overlay")?.call_method0("hide")?;
    let args = PyDict::new(c.py());
    args.set_item("target", c.getattr("store")?.getattr("end_sync_batch")?)?;
    args.set_item("name", "notes-session-flush")?;
    args.set_item("daemon", true)?;
    api.getattr("threading")?
        .call_method("Thread", (), Some(&args))?
        .call_method0("start")?;
    trace!("result=()");
    Ok(())
}

/// Close a live controller or explicitly reset an inactive one.
/// Parameters: c - controller; api - notes facade; force - include inactive controllers.
/// Returns: None.
#[pyfunction]
pub(super) fn reset_notes(c: &Obj, api: &Obj, force: bool) -> PyResult<()> {
    trace!("c=<notes> api=<facade> force={force}");
    let active = c.getattr("active")?.is_truthy()?;
    event!(c,"notes_mode.py_reset","active"=>active,"force"=>force);
    if active || force {
        if c.hasattr("_async_help_view")? {
            let view = c.getattr("_async_help_view")?;
            if !view.is_none() {
                view.call_method0("close")?;
            }
        }
        browse(c)?;
        draft(c)?;
        menus(c, api)?;
        pending(c)?;
        agents(c)?;
        close(c, api)?;
    }
    trace!("result=()");
    Ok(())
}
