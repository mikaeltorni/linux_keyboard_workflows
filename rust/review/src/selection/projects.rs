//! Project catalog edits and background service coordination.
use super::{
    find,
    goals::{mode, notes_project_export_stores},
    screens::paint,
    Obj,
};
use keyboard_workflows::trace;
use pyo3::{
    exceptions::{PyException, PyRuntimeError},
    prelude::*,
    types::{IntoPyDict, PyDict, PyList},
};
mod assignment;
mod footer;
mod jobs;
mod menu;
mod messages;
mod rename;

/// Wake the input thread after publishing a worker result.
/// Parameters: c - notes controller.
/// Returns: None.
fn wake(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let callback = c.getattr("_external_edit_wakeup")?;
    if !callback.is_none() {
        callback.call0()?;
    }
    trace!("result=()");
    Ok(())
}

/// Attach the activity monitor callback.
/// Parameters: c - controller; request - optional callback.
/// Returns: None.
#[pyfunction]
fn notes_set_github_activity_refresh(c: &Obj, request: &Obj) -> PyResult<()> {
    trace!("c=<notes> request=<callback>");
    c.setattr("_github_activity_refresh_request", request)?;
    trace!("result=()");
    Ok(())
}

/// Publish an activity snapshot and signal an open log.
/// Parameters: c - controller; entries - loaded activity.
/// Returns: None.
#[pyfunction]
fn notes_queue_github_activity_poll_complete(c: &Obj, entries: &Obj) -> PyResult<()> {
    trace!("c=<notes> entries=<private>");
    c.setattr(
        "_github_activity_entries",
        c.py()
            .import("builtins")?
            .call_method1("tuple", (entries,))?,
    )?;
    if c.getattr("active")?.is_truthy()? && c.getattr("mode")?.eq("github_activity")? {
        c.getattr("_github_activity_poll_pending")?
            .call_method0("set")?;
        wake(c)?;
    }
    trace!("result=()");
    Ok(())
}

/// Resolve the selected note's project.
/// Parameters: c - controller.
/// Returns: optional identifier.
#[pyfunction]
fn notes_selected_entry_project<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes>");
    let row = super::dates::selected(c)?
        .map(|(r, _)| r.getattr("project"))
        .transpose()?;
    trace!("result=<optional project>");
    Ok(row)
}

/// Prefer the selected tag, falling back to an unambiguous filter.
/// Parameters: c - controller.
/// Returns: optional project record.
#[pyfunction]
fn notes_resolve_export_project<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes>");
    let mut id = c.call_method0("_selected_entry_project")?;
    if id.is_none() {
        let filter = c.getattr("_project_filter")?;
        if filter.len()? == 1 {
            id = filter.try_iter()?.call_method0("__next__")?;
        }
    }
    let mut result = None;
    if id.is_truthy()? {
        let rows = c.getattr("store")?.call_method0("read_projects")?;
        c.setattr("_projects", &rows)?;
        result = find(&rows, &id)?.map(|(_, r)| r);
        if result.is_none() {
            c.getattr("logger")?.call_method(
                "warn",
                ("notes_mode.py:export_project_missing",),
                Some(&[("project_id", id)].into_py_dict(c.py())?),
            )?;
        }
    }
    trace!("result=<optional project>");
    Ok(result)
}

/// Resolve a note's tag using cached rows unless a refresh is requested.
/// Parameters: c - controller; entry - optional note; refresh - reload catalog.
/// Returns: optional project record.
#[pyfunction]
fn notes_project_for_entry<'py>(
    c: &Obj<'py>,
    entry: &Obj<'py>,
    refresh: bool,
) -> PyResult<Option<Obj<'py>>> {
    if entry.is_none() {
        return Ok(None);
    }
    let id = entry.getattr("project")?;
    if !id.is_truthy()? {
        return Ok(None);
    }
    let rows = if refresh {
        c.getattr("store")?.call_method0("read_projects")?
    } else {
        c.getattr("_projects")?
    };
    Ok(find(&rows, &id)?.map(|(_, r)| r))
}

/// Scope cycling to assigned projects when the workspace has any.
/// Parameters: c - controller.
/// Returns: ordered project IDs.
#[pyfunction]
fn notes_project_cycle_ids<'py>(c: &Obj<'py>) -> PyResult<Bound<'py, PyList>> {
    trace!("c=<notes>");
    let rows = c.getattr("store")?.call_method0("read_projects")?;
    let workspace = c.getattr("_workspace_filter_workspace")?;
    let active = c.getattr("_workspace_filter_active")?.is_truthy()? && !workspace.is_none();
    let all = PyList::empty(c.py());
    let scoped = PyList::empty(c.py());
    for row in rows.try_iter()? {
        let row = row?;
        let id = row.getattr("id")?;
        if active && row.getattr("workspace")?.eq(&workspace)? {
            scoped.append(&id)?;
        }
        all.append(id)?;
    }
    trace!("result=<project IDs>");
    Ok(if scoped.is_empty() { all } else { scoped })
}

/// Restore selection after an edit or move.
/// Parameters: c - controller; kind - catalog name; rows - new catalog; id - selected identity.
/// Returns: None.
fn select(c: &Obj, kind: &str, rows: &Obj, id: &Obj) -> PyResult<()> {
    trace!("c=<notes> kind={kind} rows=<private> id=<private>");
    c.setattr(format!("_{kind}s").as_str(), rows)?;
    c.setattr(
        format!("_{kind}_cursor").as_str(),
        find(rows, id)?.map_or(0, |(i, _)| i),
    )?;
    trace!("result=()");
    Ok(())
}

/// Move the highlighted project without changing its selection.
/// Parameters: c - controller; direction - signed step; edge - jump to boundary.
/// Returns: None.
#[pyfunction]
fn notes_reorder_selected_project(c: &Obj, direction: i64, edge: bool) -> PyResult<()> {
    trace!("c=<notes> direction={direction} edge={edge}");
    let id = c
        .getattr("_projects")?
        .get_item(c.getattr("_project_cursor")?)?
        .getattr("id")?;
    let rows = c.getattr("store")?.call_method(
        "move_project",
        (&id, direction),
        Some(&[("to_edge", edge)].into_py_dict(c.py())?),
    )?;
    select(c, "project", &rows, &id)?;
    paint(c, "project_menu")?;
    trace!("result=()");
    Ok(())
}

/// Persist a group or project editor and reopen its menu on success.
/// Parameters: c - controller; group - choose group editor.
/// Returns: None.
#[pyfunction]
fn notes_save_catalog(c: &Obj, group: bool) -> PyResult<()> {
    trace!("c=<notes> group={group}");
    let kind = if group { "group" } else { "project" };
    let name = c
        .getattr(format!("_{kind}_name_editor").as_str())?
        .getattr("buffer")?;
    let id = c.getattr(format!("_{kind}_config_id").as_str())?;
    let store = c.getattr("store")?;
    let fields = PyDict::new(c.py());
    fields.set_item("name", &name)?;
    let saved = if group {
        if id.is_none() {
            store.call_method1("add_group", (name,))?
        } else {
            store.call_method("update_group", (&id,), Some(&fields))?
        }
    } else {
        let label = c.getattr("_project_label_editor")?.getattr("buffer")?;
        let rgb = c.getattr("_project_color")?;
        let color = (rgb.get_item(0)?, rgb.get_item(1)?, rgb.get_item(2)?);
        if id.is_none() {
            store.call_method1("add_project", (name, color, label))?
        } else {
            fields.set_item("label", label)?;
            fields.set_item("color", color)?;
            store.call_method("update_project", (&id,), Some(&fields))?
        }
    };
    event!(c,format!("notes_mode.py__save_{kind}_config"),"saved"=>!saved.is_none(),"editing"=>id);
    if saved.is_none() {
        paint(c, &format!("{kind}_config"))?;
    } else {
        let rows = store.call_method0(format!("read_{kind}s").as_str())?;
        select(c, kind, &rows, &saved.getattr("id")?)?;
        c.setattr("mode", kind)?;
        paint(c, &format!("{kind}_menu"))?;
    }
    trace!("result=()");
    Ok(())
}

/// Show the pending destructive action in a popup or menu footer.
/// Parameters: c - controller; api - facade; merge - merge instead of deletion.
/// Returns: None.
#[pyfunction]
fn notes_confirm_project(c: &Obj, api: &Obj, merge: bool) -> PyResult<()> {
    trace!("c=<notes> api=<facade> merge={merge}");
    let action = if merge { "merge" } else { "delete" };
    let pending = c.getattr(format!("_pending_project_{action}").as_str())?;
    if !pending.is_none() && (!merge || pending.call_method1("get", ("stage",))?.eq("confirm")?) {
        let body = c.call_method0(format!("_project_{action}_confirmation_line").as_str())?;
        if c.getattr("confirm_overlay")?.is_none() {
            paint(c, "project_menu")?;
        } else {
            c.call_method(
                "_show_confirmation_popup",
                (body,),
                Some(&[("color", api.getattr("CONFIRM_OVERLAY_COLOR")?)].into_py_dict(c.py())?),
            )?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Format the merge direction for confirmation.
/// Parameters: c - controller; api - facade.
/// Returns: confirmation text.
#[pyfunction]
fn notes_project_merge_confirmation_line(c: &Obj, api: &Obj) -> PyResult<String> {
    let pending = c.getattr("_pending_project_merge")?;
    if pending.is_none() {
        return Ok(String::new());
    }
    let source = pending.call_method1("get", ("source_name", "?"))?;
    let dest = pending.call_method1("get", ("dest_name", "?"))?;
    api.call_method1(
        "_join_hint_segments",
        (
            format!("⚠ merge project «{source}» into «{dest}»?"),
            "enter-confirm",
            "esc-cancel",
        ),
    )?
    .extract()
}

/// Build the menu page indicator.
/// Parameters: page - zero-based page; count - total pages; hint - paging shortcut.
/// Returns: pager text.
#[pyfunction]
fn notes_slot_page_indicator(page: i64, count: i64, hint: &str) -> String {
    format!("   ⟨ page {}/{count} · {hint} cycle ⟩", page + 1)
}

/// Expose native project operations to the existing mixin.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(
        assignment::notes_assign_compose_project_by_slot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(assignment::notes_assign_project, module)?)?;
    module.add_function(wrap_pyfunction!(
        assignment::notes_assign_project_by_slot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        assignment::notes_cycle_compose_project,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        assignment::notes_cycle_selected_project,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        assignment::notes_default_workspace_project,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        footer::notes_project_completion_file_token_value,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        footer::notes_project_completion_rows,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        footer::notes_project_completion_snapshot,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(footer::notes_project_gauge, module)?)?;
    module.add_function(wrap_pyfunction!(footer::notes_project_marker, module)?)?;
    module.add_function(wrap_pyfunction!(
        footer::notes_project_metrics_for_name,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        footer::notes_project_metrics_name,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(menu::notes_arm_project_delete, module)?)?;
    module.add_function(wrap_pyfunction!(menu::notes_arm_project_merge, module)?)?;
    module.add_function(wrap_pyfunction!(menu::notes_cancel_project_merge, module)?)?;
    module.add_function(wrap_pyfunction!(menu::notes_leave_group_menu, module)?)?;
    module.add_function(wrap_pyfunction!(menu::notes_leave_project_menu, module)?)?;
    module.add_function(wrap_pyfunction!(menu::notes_leave_project_repo, module)?)?;
    module.add_function(wrap_pyfunction!(
        menu::notes_on_visibility_cache_update,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        menu::notes_pick_project_merge_destination,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        menu::notes_project_delete_confirmation_line,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        messages::notes_copy_project_prompt_body_to_clipboard,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        messages::notes_project_error_message,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(
        super::goals::notes_project_export_stores,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(notes_set_github_activity_refresh, module)?)?;
    module.add_function(wrap_pyfunction!(
        notes_queue_github_activity_poll_complete,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(notes_selected_entry_project, module)?)?;
    module.add_function(wrap_pyfunction!(notes_resolve_export_project, module)?)?;
    module.add_function(wrap_pyfunction!(notes_project_for_entry, module)?)?;
    module.add_function(wrap_pyfunction!(notes_project_cycle_ids, module)?)?;
    module.add_function(wrap_pyfunction!(notes_reorder_selected_project, module)?)?;
    module.add_function(wrap_pyfunction!(notes_save_catalog, module)?)?;
    module.add_function(wrap_pyfunction!(notes_confirm_project, module)?)?;
    module.add_function(wrap_pyfunction!(
        notes_project_merge_confirmation_line,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(notes_slot_page_indicator, module)?)?;
    module.add_function(wrap_pyfunction!(jobs::notes_queue_progress, module)?)?;
    module.add_function(wrap_pyfunction!(
        jobs::notes_start_project_export_compress,
        module
    )?)?;
    module.add_function(wrap_pyfunction!(jobs::notes_start_project_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(rename::notes_save_project_rename, module)?)?;
    trace!("result=()");
    Ok(())
}
