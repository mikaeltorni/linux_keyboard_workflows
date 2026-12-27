//! Defaults for interaction.
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyDict, PyList, PySet, PyTuple},
};
/// Reset providers state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn providers(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_external_edit_in_progress", false)?;
    c.setattr("_external_edit_wakeup", c.py().None())?;
    c.setattr("_github_activity_refresh_request", c.py().None())?;
    c.setattr("_github_activity_refreshing", false)?;
    c.setattr(
        "_github_activity_poll_pending",
        module.getattr("threading")?.call_method0("Event")?,
    )?;
    c.setattr("_github_activity_entries", PyTuple::empty(c.py()))?;
    c.setattr("_agent_status_provider", c.py().None())?;
    c.setattr("_focused_note_id_provider", c.py().None())?;
    c.setattr("_focused_note_refresh_pending", false)?;
    c.setattr("_agent_title_provider", c.py().None())?;
    c.setattr("_agent_model_provider", c.py().None())?;
    c.setattr("_agent_session_provider", c.py().None())?;
    c.setattr("_live_tmux_provider", c.py().None())?;
    c.setattr("_review_session_provider", c.py().None())?;
    c.setattr("_agent_monitor_refresh_pending", false)?;
    c.setattr("_agent_monitor_prefix_snapshot", PyDict::new(c.py()))?;
    c.setattr(
        "_external_edit_result",
        module.getattr("_EXTERNAL_EDIT_PENDING")?,
    )?;
    c.setattr("_external_edit_context", c.py().None())?;
    c.setattr("_external_edit_suspended_browse", false)?;
    c.setattr("_suspended_session", c.py().None())?;
    c.setattr("_suspending", false)?;
    trace!("result=()");
    Ok(())
}

/// Reset editors state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn editors(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_compose_images", PyList::empty(c.py()))?;
    c.setattr("_image_context", c.py().None())?;
    c.setattr("_image_cursor", 0)?;
    c.setattr("_pending_image_delete", c.py().None())?;
    c.setattr(
        "_image_action_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_image_action_result", c.py().None())?;
    c.setattr("_return_paginated", false)?;
    c.setattr("_draft_pending", false)?;
    c.setattr("_editing_store", c.py().None())?;
    c.setattr("_editing_index", c.py().None())?;
    c.setattr("_editing_note_id", c.py().None())?;
    c.setattr("_editor", module.getattr("MultiLineEditor")?.call0()?)?;
    c.setattr("_retry_editor", module.getattr("LineEditor")?.call0()?)?;
    c.setattr("_retry_note_id", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Reset dates state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn dates(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr(
        "_deadline_fields",
        ("hour", "minute", "day", "month", "year"),
    )?;
    c.setattr("_deadline_field", 0)?;
    c.setattr("_deadline_value", c.py().None())?;
    c.setattr("_notify_before_fields", ("hour", "minute", "second"))?;
    c.setattr("_notify_before_field", 0)?;
    c.setattr("_notify_before_value", c.py().None())?;
    c.setattr("_event_fields", ("hour", "minute", "day", "month", "year"))?;
    c.setattr("_event_field", 0)?;
    c.setattr("_event_value", c.py().None())?;
    c.setattr("_event_end_value", c.py().None())?;
    c.setattr("_event_editing_end", false)?;
    c.setattr("_date_editor_popup", c.py().None())?;
    c.setattr(
        "_date_phrase_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr(
        "_date_phrase_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_date_phrase_pending", c.py().None())?;
    c.setattr("_date_phrase_running", false)?;
    c.setattr("_date_phrase_status", "")?;
    c.setattr("_recurrence_window", c.py().None())?;
    c.setattr("_recurrence_window_pending", false)?;
    c.setattr("_recurrence_window_fields", ("day", "month", "year"))?;
    c.setattr("_compose_time_focus", c.py().None())?;
    c.setattr("_schedule_fields", ("hour", "minute", "second"))?;
    c.setattr("_schedule_field", 0)?;
    c.setattr("_schedule_value", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Reset calendar state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn calendar(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_help_page", 0)?;
    c.setattr("_help_return_mode", c.py().None())?;
    c.setattr("_help_search_query", "")?;
    c.setattr("_help_search_active", false)?;
    c.setattr("_inline_edit_help_visible", false)?;
    let now = module
        .getattr("datetime")?
        .call_method0("now")?
        .call_method0("astimezone")?;
    c.setattr("_calendar_year", now.getattr("year")?)?;
    c.setattr("_calendar_month", now.getattr("month")?)?;
    c.setattr("_recurring_week_offset", 0)?;
    trace!("result=()");
    Ok(())
}

/// Reset compose state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn compose(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_compose_priority", c.py().None())?;
    c.setattr("_compose_pinned", false)?;
    c.setattr("_compose_notify", true)?;
    c.setattr("_compose_project", c.py().None())?;
    c.setattr("_compose_agent_harness", c.py().None())?;
    c.setattr("_compose_agent_model", c.py().None())?;
    c.setattr("_compose_agent_effort", c.py().None())?;
    c.setattr("_compose_daily", false)?;
    c.setattr("_compose_night_mode", false)?;
    c.setattr("_compose_cannot_one_agent", false)?;
    c.setattr("_todo_quick", false)?;
    c.setattr("_daily_entries", PyList::empty(c.py()))?;
    c.setattr("_daily_box_shown", false)?;
    c.setattr("_event_timeline_text", "")?;
    c.setattr("_event_timeline_items", 0)?;
    c.setattr(
        "_timeline_direction",
        module.getattr("TIMELINE_DEFAULT_DIRECTION")?,
    )?;
    c.setattr("_timeline_hours", module.getattr("TIMELINE_DEFAULT_HOURS")?)?;
    c.setattr("_timeline_user_cycled", false)?;
    c.setattr("_auto_shutdown", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Reset projects state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn projects(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_projects", PyList::empty(c.py()))?;
    c.setattr("_project_cursor", 0)?;
    c.setattr("_project_return", "view")?;
    c.setattr("_project_config_id", c.py().None())?;
    c.setattr(
        "_project_name_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr(
        "_project_label_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr(
        "_project_color",
        PyList::new(
            c.py(),
            module
                .getattr("_PROJECT_DEFAULT_COLOR")?
                .extract::<Vec<i64>>()?,
        )?,
    )?;
    c.setattr("_project_field", 0)?;
    c.setattr("_project_rename_id", c.py().None())?;
    c.setattr(
        "_project_rename_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_project_filter", PySet::empty(c.py())?)?;
    c.setattr("_filter_cursor", 0)?;
    trace!("result=()");
    Ok(())
}

/// Reset filters state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn filters(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_tags", PyList::empty(c.py()))?;
    c.setattr("_tag_cursor", 0)?;
    c.setattr("_tag_page", 0)?;
    c.setattr("_tag_return", "view")?;
    c.setattr("_tag_target_note_id", c.py().None())?;
    c.setattr("_tag_config_id", c.py().None())?;
    c.setattr("_tag_name_editor", module.getattr("LineEditor")?.call0()?)?;
    c.setattr(
        "_tag_color",
        PyList::new(
            c.py(),
            module
                .getattr("_PROJECT_DEFAULT_COLOR")?
                .extract::<Vec<i64>>()?,
        )?,
    )?;
    c.setattr("_tag_field", 0)?;
    c.setattr("_tag_filter", PySet::empty(c.py())?)?;
    c.setattr("_harness_filter", PySet::empty(c.py())?)?;
    c.setattr("_model_filter", PySet::empty(c.py())?)?;
    c.setattr("_effort_filter", PySet::empty(c.py())?)?;
    let draft = PyDict::new(c.py());
    for category in module.getattr("FILTER_CATEGORIES")?.try_iter()? {
        draft.set_item(category?, PySet::empty(c.py())?)?;
    }
    c.setattr("_filter_draft", draft)?;
    c.setattr("_filter_category", 0)?;
    c.setattr("_workspace_filter_active", false)?;
    c.setattr("_workspace_filter", PySet::empty(c.py())?)?;
    c.setattr("_workspace_filter_workspace", c.py().None())?;
    c.setattr("_workspace_filter_include_unprojected", false)?;
    c.setattr("_workspace_top_count", 0)?;
    c.setattr("_session_workspace", c.py().None())?;
    c.setattr(
        "_workspace_filter_modes",
        c.call_method0("_load_persisted_workspace_filter_modes")?,
    )?;
    trace!("result=()");
    Ok(())
}

/// Reset boards state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn boards(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_trello_step", "")?;
    c.setattr("_trello_project_id", c.py().None())?;
    c.setattr("_trello_workspace", c.py().None())?;
    c.setattr("_trello_orgs", PyList::empty(c.py()))?;
    c.setattr("_trello_org_cursor", 0)?;
    c.setattr("_trello_boards", PyList::empty(c.py()))?;
    c.setattr("_trello_board_cursor", 0)?;
    c.setattr("_trello_message", "")?;
    c.setattr("_trello_busy", false)?;
    c.setattr("_trello_generation", 0)?;
    c.setattr("_groups", PyList::empty(c.py()))?;
    c.setattr("_group_cursor", 0)?;
    c.setattr("_group_members_id", c.py().None())?;
    c.setattr("_group_member_cursor", 0)?;
    c.setattr("_group_config_id", c.py().None())?;
    c.setattr("_group_name_editor", module.getattr("LineEditor")?.call0()?)?;
    c.setattr("_group_filter", PySet::empty(c.py())?)?;
    trace!("result=()");
    Ok(())
}

/// Reset dispatch state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn dispatch(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_dispatch_skill_catalog", PyList::empty(c.py()))?;
    c.setattr("_dispatch_skill_cursor", 0)?;
    c.setattr("_dispatch_skill_note_id", c.py().None())?;
    c.setattr("_dispatch_skill_picked", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_stage", c.py().None())?;
    c.setattr("_dispatch_prompt_catalog", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_skills", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_rows", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_projects", PyList::empty(c.py()))?;
    c.setattr("_dispatch_prompt_scoped", false)?;
    c.setattr("_dispatch_prompt_cursor", 0)?;
    c.setattr(
        "_dispatch_prompt_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    trace!("result=()");
    Ok(())
}

/// Reset selection state for a new controller session.
/// Parameters: c - notes controller.
/// Returns: success or the original Python initialization error.
pub(super) fn selection(c: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("_compose_tags", PyList::empty(c.py()))?;
    c.setattr("_marked_ids", PySet::empty(c.py())?)?;
    c.setattr("_shift_select_anchor", c.py().None())?;
    c.setattr("_shift_range_ids", PySet::empty(c.py())?)?;
    c.setattr("_browse_move_fired", PySet::empty(c.py())?)?;
    c.setattr("_browse_move_press_depth", PyDict::new(c.py()))?;
    c.setattr("_browse_move_first_press_at", PyDict::new(c.py()))?;
    c.setattr("_browse_move_cool_until", PyDict::new(c.py()))?;
    c.setattr("_browse_move_suppression_logged", PySet::empty(c.py())?)?;
    c.setattr("_sweep_code", c.py().None())?;
    c.setattr("_sweep_action", c.py().None())?;
    c.setattr("_sweep_batch_open", false)?;
    trace!("result=()");
    Ok(())
}

/// Reset confirmation state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn confirmation(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_pending_delete", c.py().None())?;
    c.setattr("_pending_project_delete", c.py().None())?;
    c.setattr(
        "_project_delete_name_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_pending_project_merge", c.py().None())?;
    c.setattr("_pending_paste", c.py().None())?;
    c.setattr("_pending_prompt_copy", c.py().None())?;
    c.setattr("_pending_agent_untagged", c.py().None())?;
    c.setattr("_pending_cannot_one_agent", c.py().None())?;
    c.setattr("_cannot_one_agent_bypass", false)?;
    c.setattr("_pending_original_restore", c.py().None())?;
    c.setattr("_missing_original_timer", c.py().None())?;
    c.setattr("_confirm_popup_generation", 0)?;
    c.setattr("_todo_handoff_timer", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Reset push state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn push(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_pending_unpushed_push", c.py().None())?;
    c.setattr("_unpushed_push_candidates", PyTuple::empty(c.py()))?;
    c.setattr("_unpushed_push_cursor", 0)?;
    c.setattr("_unpushed_push_reviewed_path", c.py().None())?;
    c.setattr("_unpushed_push_reviewed_paths", PySet::empty(c.py())?)?;
    c.setattr("_merge_conflict_results", PyList::empty(c.py()))?;
    c.setattr("_merge_instance_picker", c.py().None())?;
    c.setattr("_codex_instance_picker", c.py().None())?;
    c.setattr("_codex_retarget_run", c.py().None())?;
    c.setattr("_pending_push_result", c.py().None())?;
    c.setattr("_reset_schedule", c.py().None())?;
    c.setattr("_pending_reset_warning", c.py().None())?;
    c.setattr("_continue_agent", module.getattr("continue_note_agent")?)?;
    c.setattr(
        "_note_registry_link",
        module.getattr("note_has_registry_link")?,
    )?;
    trace!("result=()");
    Ok(())
}
