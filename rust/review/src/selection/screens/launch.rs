//! Agent menu completion and terminal launch decisions. Desktop effects stay on Python callbacks.
use super::super::input::swallowed;
use super::*;
use pyo3::exceptions::{PyException, PyValueError};
mod attach;
mod picker;
mod promote;
mod sending;
mod sessions;
mod terminal;
mod transfer;

/// Copy mutable selections before invoking callbacks.
/// Parameters: rows - current list or iterable.
/// Returns: detached list.
fn snapshot<'py>(rows: &Obj<'py>) -> PyResult<Obj<'py>> {
    rows.py().import("builtins")?.call_method1("list", (rows,))
}

/// Restore the browse screen after completing an action.
/// Parameters: c - controller.
/// Returns: None.
fn browse(c: &Obj) -> PyResult<()> {
    c.setattr("mode", "view")?;
    paint(c, "view")
}

/// Resolve a possibly unset text field.
/// Parameters: c - controller or record; key - field name.
/// Returns: its text or the empty string.
fn text(c: &Obj, key: &str) -> PyResult<String> {
    Ok(c.getattr(key)?
        .extract::<Option<String>>()?
        .unwrap_or_default())
}

/// Bind the launch operations to the existing notes facade.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    macro_rules! expose {
        ($owner:ident, $($name:ident),+) => {
            $(module.add_function(wrap_pyfunction!($owner::$name,module)?)?;)+
        }
    }
    expose!(
        sessions,
        notes_session_action,
        notes_launch_session_batches,
        notes_launch_background_session_jobs,
        notes_launch_interactive_workspace_batch
    );
    expose!(
        terminal,
        notes_build_agent_argv,
        notes_agent_launch_extra_env,
        notes_launch_agent_now
    );
    expose!(
        sending,
        notes_launch_agent,
        notes_launch_dispatch_prompt,
        notes_launch_retry
    );
    expose!(
        picker,
        notes_advance_dispatch_prompt,
        notes_cancel_dispatch_skills,
        notes_clear_dispatch_prompt,
        notes_dispatch_prompt_row_count,
        notes_maybe_confirm_cannot_one_agent,
        notes_change_agent_untagged_folder,
        notes_launch_hint
    );
    expose!(
        attach,
        notes_place_session_window,
        notes_spawn_session_attach,
        notes_wait_for_session_window,
        notes_wait_for_session_windows
    );
    expose!(
        promote,
        notes_resolve_agent_path_for_note,
        notes_send_marked_to_agent,
        notes_send_saved_note_to_agent,
        notes_promote_todo_to_in_progress_and_agent,
        notes_promote_agent_send_note_to_in_progress,
        notes_send_agent_untagged_to_folder
    );
    expose!(
        transfer,
        notes_refresh_transfer_token_estimate_from_prompt,
        notes_stay_in_transfer_after_model_edit,
        notes_run_transfer_launch,
        notes_run_transfer_launch_fallback
    );
    expose!(
        picker,
        notes_show_launch_popup,
        notes_save_dispatch_skills,
        notes_toggle_dispatch_prompt_row
    );
    Ok(())
}
