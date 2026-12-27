//! Defaults for clone transfer.
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyList, PySet},
};
/// Reset clone state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn clone(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_repo_choices", PyList::empty(c.py()))?;
    c.setattr("_repo_cursor", 0)?;
    c.setattr("_repo_project_id", c.py().None())?;
    c.setattr("_repo_return", "project")?;
    c.setattr("_agent_repo_confirm_after_tag", c.py().None())?;
    c.setattr("_clone_owner", module.getattr("CLONE_DEFAULT_OWNER")?)?;
    c.setattr("_clone_owners_query", PyList::empty(c.py()))?;
    c.setattr("_clone_rows", PyList::empty(c.py()))?;
    c.setattr("_clone_cursor", 0)?;
    c.setattr("_clone_marked", PySet::empty(c.py())?)?;
    c.setattr("_clone_show_on_disk", false)?;
    c.setattr("_clone_pending", false)?;
    c.setattr("_clone_message", "")?;
    c.setattr("_clone_link_project_id", c.py().None())?;
    c.setattr(
        "_clone_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_clone_list_generation", 0)?;
    c.setattr("_clone_list_result", c.py().None())?;
    c.setattr("_clone_progress", c.py().None())?;
    c.setattr("_clone_from_cache", false)?;
    c.setattr("_clone_cache_age_seconds", c.py().None())?;
    c.setattr("_clone_job_pending", false)?;
    c.setattr("_clone_job_result", c.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Reset clone setup state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn clone_setup(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_clone_run_items", PyList::empty(c.py()))?;
    c.setattr("_clone_run_index", 0)?;
    c.setattr("_clone_run_total", 0)?;
    c.setattr("_clone_run_ok", 0)?;
    c.setattr("_clone_run_failed", PyList::empty(c.py()))?;
    c.setattr("_clone_run_stage", "")?;
    c.setattr("_clone_run_detail", "")?;
    c.setattr("_clone_run_stage_percent", 0)?;
    c.setattr("_clone_run_overall_percent", 0)?;
    c.setattr("_clone_run_repo_name", "")?;
    c.setattr("_clone_setup_queue", PyList::empty(c.py()))?;
    c.setattr("_clone_setup_item", c.py().None())?;
    c.setattr(
        "_clone_setup_name_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr(
        "_clone_setup_label_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_clone_setup_field", 0)?;
    c.setattr("_clone_setup_color", vec![40, 100, 180])?;
    c.setattr(
        "_clone_owner_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_clone_favourites", PyList::empty(c.py()))?;
    c.setattr("_clone_fav_cursor", 0)?;
    c.setattr("_clone_fav_marked", PySet::empty(c.py())?)?;
    trace!("result=()");
    Ok(())
}

/// Reset transfer state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn transfer(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_worktree_choices", PyList::empty(c.py()))?;
    c.setattr("_transfer_editor", module.getattr("LineEditor")?.call0()?)?;
    c.setattr("_transfer_note_id", c.py().None())?;
    c.setattr("_transfer_section", c.py().None())?;
    c.setattr("_transfer_compact", false)?;
    c.setattr("_transfer_message", c.py().None())?;
    c.setattr("_transfer_token_estimate", 0)?;
    c.setattr("_transfer_transcript_preview", c.py().None())?;
    c.setattr("_worktree_cursor", 0)?;
    c.setattr("_worktree_message", c.py().None())?;
    trace!("result=()");
    Ok(())
}
