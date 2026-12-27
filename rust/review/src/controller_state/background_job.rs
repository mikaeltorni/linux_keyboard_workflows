//! Defaults for background job.
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyDict, PyList, PySet, PyTuple},
};
/// Reset jobs state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn jobs(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr(
        "_goal_refinement_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_goal_refinement_pending", c.py().None())?;
    c.setattr(
        "_goal_refinement_progress",
        module
            .getattr("GoalRefinementProgress")?
            .call1((0, "Queued…"))?,
    )?;
    c.setattr("_goal_refinement_result", c.py().None())?;
    c.setattr("_goal_refinement_running", false)?;
    c.setattr("_goal_refinement_applying", false)?;
    c.setattr("_goal_refinement_request_id", 0)?;
    c.setattr("_goal_refinement_targets", PyTuple::empty(c.py()))?;
    c.setattr("_goal_refinement_stores", PyDict::new(c.py()))?;
    c.setattr("_goal_questions", PyTuple::empty(c.py()))?;
    c.setattr(
        "_goal_answer_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_goal_accept_enter_held", false)?;
    c.setattr(
        "_task_split_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_task_split_pending", c.py().None())?;
    c.setattr("_task_split_request_id", 0)?;
    c.setattr("_task_split_target", c.py().None())?;
    c.setattr("_task_split_result", c.py().None())?;
    c.setattr("_task_split_running", false)?;
    c.setattr("_task_split_applying", false)?;
    c.setattr(
        "_task_split_prompt_editor",
        module.getattr("LineEditor")?.call0()?,
    )?;
    c.setattr("_backlog_review_entries", PyTuple::empty(c.py()))?;
    c.setattr("_backlog_review_ids", PyTuple::empty(c.py()))?;
    c.setattr("_backlog_review_index", 0)?;
    c.setattr("_backlog_review_active", false)?;
    c.setattr("_backlog_review_unavailable_ids", PySet::empty(c.py())?)?;
    c.setattr("_model_catalog_discovered", PyDict::new(c.py()))?;
    c.setattr(
        "_model_catalog_refresh_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_model_catalog_refresh_result", c.py().None())?;
    c.setattr("_model_catalog_refresh_pending", false)?;
    trace!("result=()");
    Ok(())
}

/// Reset worktrees state for a new controller session.
/// Parameters: c - notes controller; module - Python factories and preferences.
/// Returns: success or the original Python initialization error.
pub(super) fn worktrees(c: &Bound<PyAny>, module: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes> module=<state>");
    c.setattr("_commit_log_project_id", c.py().None())?;
    c.setattr("_commit_log_project_name", "")?;
    c.setattr("_commit_log_repo_path", "")?;
    c.setattr("_commit_log", c.py().None())?;
    c.setattr("_commit_log_cursor", 0)?;
    c.setattr("_commit_log_pending", false)?;
    c.setattr("_commit_log_message", "")?;
    c.setattr(
        "_commit_log_lock",
        module.getattr("threading")?.call_method0("Lock")?,
    )?;
    c.setattr("_commit_log_result", c.py().None())?;
    c.setattr("_worktree_diff_rows", PyList::empty(c.py()))?;
    c.setattr("_worktree_diff_partial", PyTuple::empty(c.py()))?;
    c.setattr("_worktree_diff_cursor", 0)?;
    c.setattr("_worktree_diff_filter", PySet::empty(c.py())?)?;
    c.setattr("_worktree_diff_projects", PyList::empty(c.py()))?;
    c.setattr("_worktree_diff_page", 0)?;
    c.setattr("_agent_worktree_launch", c.py().None())?;
    c.setattr("_behind_by_note_id", PyDict::new(c.py()))?;
    c.setattr("_behind_scale_max", 0)?;
    c.setattr("_behind_worktree_path_cache", PyDict::new(c.py()))?;
    trace!("result=()");
    Ok(())
}

/// Reset browse state for a new controller session.
/// Parameters: c - notes controller.
/// Returns: success or the original Python initialization error.
pub(super) fn browse(c: &Bound<PyAny>) -> PyResult<()> {
    trace!("c=<notes>");
    c.setattr("active", false)?;
    c.setattr("mode", "view")?;
    c.setattr("list_kind", "active")?;
    c.setattr("notes", PyList::empty(c.py()))?;
    c.setattr("_last_edited_sort", false)?;
    c.setattr(
        "_chronotype_sort",
        c.call_method0("_read_persisted_chronotype_sort")?,
    )?;
    c.setattr(
        "bench_revealed",
        c.call_method0("_read_persisted_bench_reveal")?,
    )?;
    c.setattr("_benched_hidden", 0)?;
    c.setattr("_benched_total", 0)?;
    c.setattr("entries", PyList::empty(c.py()))?;
    c.setattr("in_progress_entries", PyList::empty(c.py()))?;
    c.setattr("scheduled_entries", PyList::empty(c.py()))?;
    c.setattr("blocked_entries", PyList::empty(c.py()))?;
    c.setattr("_project_completion_cache", c.py().None())?;
    c.setattr("_project_completion_file_token", c.py().None())?;
    trace!("result=()");
    Ok(())
}
