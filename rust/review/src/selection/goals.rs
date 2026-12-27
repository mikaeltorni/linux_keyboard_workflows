//! Coordinate backlog review and route selected notes to background operations.
use super::{dates::selected, edit::metadata, find, paste::cursor, screens::paint, Obj};
use keyboard_workflows::trace;
use pyo3::{
    exceptions::PyRuntimeError,
    prelude::*,
    types::{IntoPyDict, PyDict, PyTuple},
};
mod dump;
mod refinement;
mod split;

/// Snapshot native iteration results in Python display order.
/// Parameters: rows - entries; field - optional attribute name.
/// Returns: immutable rows or requested attribute values.
fn snapshot<'py>(rows: &Obj<'py>, field: Option<&str>) -> PyResult<Bound<'py, PyTuple>> {
    trace!("rows=<private> field={field:?}");
    let mut items = vec![];
    for row in rows.try_iter()? {
        let row = row?;
        items.push(if let Some(key) = field {
            row.getattr(key)?
        } else {
            row
        });
    }
    let result = PyTuple::new(rows.py(), items)?;
    trace!("result=<private>");
    Ok(result)
}

/// Set a controller mode and its overlay color.
/// Parameters: c - controller; mode - new mode; color - overlay color.
/// Returns: None.
pub(super) fn mode(c: &Obj, mode: &str, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> mode={mode} color={color:?}");
    c.setattr("mode", mode)?;
    c.getattr("overlay")?.call_method1("set_color", (color,))?;
    trace!("result=()");
    Ok(())
}

/// Capture all todo entries, including filtered rows.
/// Parameters: c - controller; color - review overlay color.
/// Returns: None.
#[pyfunction]
fn open_backlog(c: &Obj, color: &Obj) -> PyResult<()> {
    trace!("c=<notes> color={color:?}");
    let rows = snapshot(
        &c.getattr("store")?.call_method0("read_entries_sorted")?,
        None,
    )?;
    let ids = snapshot(&rows, Some("id"))?;
    c.setattr("_backlog_review_entries", rows)?;
    c.setattr("_backlog_review_ids", &ids)?;
    c.setattr("_backlog_review_index", 0)?;
    c.setattr("_backlog_review_active", true)?;
    c.getattr("_backlog_review_unavailable_ids")?
        .call_method0("clear")?;
    mode(c, "backlog_review", color)?;
    paint(c, "backlog_review")?;
    c.getattr("logger")?.call_method(
        "info",
        ("notes_mode.py:backlog_review_opened",),
        Some(&[("count", ids.len())].into_py_dict(c.py())?),
    )?;
    trace!("result=()");
    Ok(())
}

/// Locate the available row at the current review position.
/// Parameters: c - controller.
/// Returns: selected entry or None.
#[pyfunction]
fn backlog_target<'py>(c: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes>");
    let index = c.getattr("_backlog_review_index")?.extract::<usize>()?;
    let rows = c.getattr("_backlog_review_entries")?;
    if index < rows.len()? {
        let row = rows.get_item(index)?;
        if !c
            .getattr("_backlog_review_unavailable_ids")?
            .contains(row.getattr("id")?)?
        {
            trace!("result=<note>");
            return Ok(Some(row));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Advance the snapshot by identity without inserting newly generated children.
/// Parameters: c - controller.
/// Returns: None.
fn advance(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let index = c.getattr("_backlog_review_index")?.extract::<usize>()?;
    let id = c.getattr("_backlog_review_ids")?.get_item(index)?;
    let rows = c.getattr("store")?.call_method0("read_entries_sorted")?;
    if let Some((_, entry)) = find(&rows, &id)? {
        let list = c
            .py()
            .import("builtins")?
            .getattr("list")?
            .call1((c.getattr("_backlog_review_entries")?,))?;
        list.set_item(index, entry)?;
        c.setattr("_backlog_review_entries", snapshot(&list, None)?)?;
    } else {
        c.getattr("_backlog_review_unavailable_ids")?
            .call_method1("add", (id,))?;
    }
    c.setattr("_backlog_review_index", index + 1)?;
    trace!("result=()");
    Ok(())
}

/// Reopen the appropriate view after a proposal is applied or cancelled.
/// Parameters: c - controller; applied - advance review; review - review color; browse - normal color.
/// Returns: None.
#[pyfunction]
fn resume_backlog(c: &Obj, applied: bool, review: &Obj, browse: &Obj) -> PyResult<()> {
    trace!("c=<notes> applied={applied} review={review:?} browse={browse:?}");
    let active = c.getattr("_backlog_review_active")?.is_truthy()?;
    if active && applied {
        advance(c)?;
    }
    let (name, color) = if active {
        ("backlog_review", review)
    } else {
        ("view", browse)
    };
    mode(c, name, color)?;
    paint(c, name)?;
    trace!("result=()");
    Ok(())
}

/// Collect marked notes before any assignment changes their order.
/// Parameters: c - controller.
/// Returns: marked rows in display order.
pub(super) fn marked_rows<'py>(c: &Obj<'py>) -> PyResult<Vec<Obj<'py>>> {
    trace!("c=<notes>");
    let mut rows = vec![];
    for index in c.call_method0("_marked_display_indices")?.try_iter()? {
        let row = c.call_method1("_entry_at_unified_index", (index?,))?;
        if !row.is_none() {
            rows.push(row);
        }
    }
    trace!("result=<marked rows>");
    Ok(rows)
}

/// Resolve marks in display order or use the highlighted entry.
/// Parameters: c - controller.
/// Returns: immutable selection.
#[pyfunction]
fn goal_targets<'py>(c: &Obj<'py>) -> PyResult<Bound<'py, PyTuple>> {
    trace!("c=<notes>");
    let mut rows = vec![];
    if c.getattr("_marked_ids")?.is_truthy()? {
        rows = marked_rows(c)?;
    } else if let Some((row, _)) = selected(c)? {
        rows.push(row);
    }
    let result = PyTuple::new(c.py(), rows)?;
    trace!("result=<private>");
    Ok(result)
}

/// Select a supplied review entry or read the current display selection.
/// Parameters: c - controller; target - optional review entry.
/// Returns: immutable selection.
fn targets<'py>(c: &Obj<'py>, target: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes> target=<private>");
    let result = if target.is_none() {
        c.call_method0("_goal_selected_targets")?
    } else {
        PyTuple::new(c.py(), [target])?.into_any()
    };
    trace!("result=<private>");
    Ok(result)
}

/// Resolve a snapshot entry to the todo store or a displayed entry to its owner.
/// Parameters: c - controller; row - selected entry.
/// Returns: source store or None.
fn source<'py>(c: &Obj<'py>, row: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<notes> row=<note>");
    let result = if c.getattr("_backlog_review_active")?.is_truthy()? {
        c.getattr("store")?
    } else {
        c.call_method1("_store_for_note_id", (row.getattr("id")?,))?
    };
    trace!("result=<store>");
    Ok(result)
}

/// Collect all workflow stores for project context.
/// Parameters: c - controller; history - include archived entries.
/// Returns: named workflow stores.
#[pyfunction]
pub(super) fn notes_project_export_stores<'py>(
    c: &Obj<'py>,
    history: bool,
) -> PyResult<Bound<'py, PyDict>> {
    trace!("c=<notes> history={history}");
    let result = PyDict::new(c.py());
    for (name, field) in [
        ("Todo", "store"),
        ("In progress", "in_progress_store"),
        ("Scheduled", "scheduled_store"),
        ("Blocked", "blocked_store"),
        ("Done", "done_store"),
    ] {
        result.set_item(name, c.getattr(field)?)?;
    }
    if history {
        result.set_item("History", c.getattr("history_store")?)?;
    }
    trace!("result=<stores>");
    Ok(result)
}

/// Index project or note rows by stable identity.
/// Parameters: rows - store entries; key - identity attribute; text - retain only the original text.
/// Returns: private identity map.
fn index_by<'py>(rows: &Obj<'py>, key: &str, text: bool) -> PyResult<Bound<'py, PyDict>> {
    trace!("rows=<private> key={key} text={text}");
    let result = PyDict::new(rows.py());
    for row in rows.try_iter()? {
        let row = row?;
        result.set_item(
            row.getattr(key)?,
            if text { row.getattr("text")? } else { row },
        )?;
    }
    trace!("result=<private>");
    Ok(result)
}

/// Refresh the selection and reveal the surviving cursor after an accepted proposal.
/// Parameters: c - controller.
/// Returns: None.
fn applied(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    c.call_method0("_clear_multi_select")?;
    c.call_method0("_reload_active_lists")?;
    let notes = c.getattr("notes")?;
    let index = cursor(c, &notes)?.unwrap_or(0);
    c.setattr("cursor", index)?;
    let revealed = c.getattr("revealed")?.extract::<isize>()?;
    c.setattr(
        "revealed",
        revealed.max((notes.len()? as isize).min(index + 1)),
    )?;
    c.call_method(
        "_return_from_backlog_action",
        (),
        Some(&[("applied", true)].into_py_dict(c.py())?),
    )?;
    trace!("result=()");
    Ok(())
}

/// Advance the request counter before dispatching a fresh generation.
/// Parameters: c - controller; field - generation counter.
/// Returns: worker request identity.
fn next_request(c: &Obj, field: &str) -> PyResult<u64> {
    trace!("c=<notes> field={field}");
    let id = c.getattr(field)?.extract::<u64>()? + 1;
    c.setattr(field, id)?;
    trace!("result={id}");
    Ok(id)
}

/// Check whether a proposal is available for application.
/// Parameters: result - proposal or None.
/// Returns: whether the worker can persist the result.
fn ready(result: &Obj) -> PyResult<bool> {
    trace!("result=<private>");
    let accepted = !result.is_none() && result.getattr("status")?.eq("ready")?;
    trace!("result={accepted}");
    Ok(accepted)
}

/// Expose controller operations to the Python worker adapters.
/// Parameters: module - review extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(open_backlog, module)?)?;
    module.add_function(wrap_pyfunction!(backlog_target, module)?)?;
    module.add_function(wrap_pyfunction!(resume_backlog, module)?)?;
    module.add_function(wrap_pyfunction!(goal_targets, module)?)?;
    module.add_function(wrap_pyfunction!(dump::compose_dump, module)?)?;
    module.add_function(wrap_pyfunction!(dump::save_dump, module)?)?;
    module.add_function(wrap_pyfunction!(dump::prepare_dump, module)?)?;
    module.add_function(wrap_pyfunction!(dump::assign_dump, module)?)?;
    module.add_function(wrap_pyfunction!(dump::drain_dump, module)?)?;
    module.add_function(wrap_pyfunction!(refinement::start_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(refinement::prepare_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(refinement::generate_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(refinement::apply_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(refinement::drain_refinement, module)?)?;
    module.add_function(wrap_pyfunction!(split::start_split, module)?)?;
    module.add_function(wrap_pyfunction!(split::split_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(split::prepare_split, module)?)?;
    module.add_function(wrap_pyfunction!(split::generate_split, module)?)?;
    module.add_function(wrap_pyfunction!(split::apply_split, module)?)?;
    module.add_function(wrap_pyfunction!(split::drain_split, module)?)?;
    trace!("result=()");
    Ok(())
}
