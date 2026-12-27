//! Refresh filtered lists and keep the selected note visible.
use super::{find, note_index, Obj, BLOCKS};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList},
};

/// Reload collections in display preparation order, counting hidden entries once.
/// Parameters: c - notes controller.
/// Returns: None.
#[pyfunction]
fn reload_blocks(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let py = c.py();
    c.setattr(
        "_active_lists_file_token",
        c.call_method0("_project_completion_file_token_value")?,
    )?;
    c.setattr("_benched_hidden", 0)?;
    c.setattr("_benched_total", 0)?;
    let preserve = [("preserve_due_notifications", true)].into_py_dict(py)?;
    for index in [0, 1, 3, 2] {
        let (rows, name) = BLOCKS[index];
        let store = c.getattr(name)?;
        let entries = if store.is_none() && index != 2 {
            PyList::empty(py).into_any()
        } else {
            let snapshot = store.call_method0("read_entries_sorted")?;
            let filtered = c.call_method(
                "_filter_entries",
                (snapshot,),
                (index >= 2).then_some(&preserve),
            )?;
            c.call_method1("_exclude_benched", (filtered,))?
        };
        c.setattr(rows, entries)?;
        if index == 0 {
            c.call_method0("_pin_current_workspace_in_progress")?;
        }
    }
    c.setattr(
        "entries",
        c.getattr("entries")?
            .add(c.call_method0("_trello_entries")?)?,
    )?;
    c.call_method0("_sync_combined_notes")?;
    c.setattr("_project_completion_cache", py.None())?;
    c.setattr("_project_completion_file_token", py.None())?;
    trace!("result=()");
    Ok(())
}

/// Reveal a selected row without collapsing an expanded page.
/// Parameters: c - controller; row - requested position; limit - cap at visible size.
/// Returns: None.
fn reveal(c: &Obj, row: usize, limit: bool) -> PyResult<()> {
    trace!("c=<notes> row={row} limit={limit}");
    c.setattr("cursor", row)?;
    let mut next = row + 1;
    if limit {
        next = next.min(c.getattr("notes")?.len()?);
    }
    let previous = c.getattr("revealed")?.extract::<usize>()?;
    c.setattr("revealed", previous.max(next))?;
    trace!("result=()");
    Ok(())
}

/// Restore by stable identity or keep the same physical position after reordering.
/// Parameters: c - controller; target - optional identity; limit - cap reveal count for tagging.
/// Returns: None.
#[pyfunction]
#[pyo3(signature=(c,target,limit))]
fn reload_selection(c: &Obj, target: Option<&Obj>, limit: bool) -> PyResult<()> {
    trace!("c=<notes> target=<private> limit={limit}");
    let selected = c.getattr("cursor")?.extract::<usize>()?;
    c.call_method0("_reload_active_lists")?;
    let total = c.getattr("notes")?.len()?;
    let row = target
        .map(|id| note_index(c, id, true))
        .transpose()?
        .flatten()
        .unwrap_or(selected.min(total.saturating_sub(1)));
    reveal(c, row, limit)?;
    trace!("result=()");
    Ok(())
}

/// Locate an active note without changing the selection when absent.
/// Parameters: c - controller; id - stable identity.
/// Returns: true when the cursor moved to the note.
#[pyfunction]
fn focus_note(c: &Obj, id: &Obj) -> PyResult<bool> {
    trace!("c=<notes> id=<private>");
    let index = note_index(c, id, true)?;
    if let Some(row) = index {
        reveal(c, row, true)?;
    }
    trace!("result={}", index.is_some());
    Ok(index.is_some())
}

/// Refresh the current list after deletion and clamp the visible range.
/// Parameters: c - controller; history - whether to reload an auxiliary store.
/// Returns: None.
#[pyfunction]
fn refresh_notes(c: &Obj, history: bool) -> PyResult<()> {
    trace!("c=<notes> history={history}");
    if !c.getattr("active")?.is_truthy()? {
        trace!("result=()");
        return Ok(());
    }
    if history {
        let store = c.call_method0("_aux_store")?;
        let entries = if store.is_none() {
            PyList::empty(c.py()).into_any()
        } else {
            store.call_method0("read_entries_sorted")?
        };
        c.setattr("entries", &entries)?;
        c.setattr("in_progress_entries", PyList::empty(c.py()))?;
        c.setattr("blocked_entries", PyList::empty(c.py()))?;
        let texts = entries
            .try_iter()?
            .map(|entry| entry?.getattr("text"))
            .collect::<PyResult<Vec<_>>>()?;
        c.setattr("notes", texts)?;
    } else {
        c.setattr("_tags", c.getattr("store")?.call_method0("read_tags")?)?;
        c.call_method0("_reload_active_lists")?;
    }
    let count = c.getattr("notes")?.len()?;
    let row = c
        .getattr("cursor")?
        .extract::<usize>()?
        .min(count.saturating_sub(1));
    let shown = c
        .getattr("revealed")?
        .extract::<usize>()?
        .max(row + 1)
        .min(count);
    c.setattr("cursor", row)?;
    c.setattr("revealed", shown)?;
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_view")?,))?;
    trace!("result=()");
    Ok(())
}

/// Reopen the edited collection and reselect the saved identity.
/// Parameters: c - controller; store - edited collection; id - stable identity.
/// Returns: None.
#[pyfunction]
fn return_to_note(c: &Obj, store: &Obj, id: &Obj) -> PyResult<()> {
    trace!("c=<notes> store=<collection> id=<private>");
    let origin = if !store.is_none() && store.is(&c.getattr("done_store")?) {
        "done"
    } else if !store.is_none() && store.is(&c.getattr("history_store")?) {
        "history"
    } else {
        "active"
    };
    let kwargs = PyDict::new(c.py());
    kwargs.set_item("note_id", id)?;
    kwargs.set_item("origin", origin)?;
    c.call_method(
        "log_entry",
        ("notes_mode.py__return_to_edited_view",),
        Some(&kwargs),
    )?;
    for field in ["_editing_store", "_editing_index", "_editing_note_id"] {
        c.setattr(field, c.py().None())?;
    }
    let row = if origin == "active" {
        let args = PyDict::new(c.py());
        args.set_item("from_top", true)?;
        args.set_item("paginated", c.getattr("paginated")?)?;
        c.call_method("enter_view", (), Some(&args))?;
        note_index(c, id, true)?
    } else {
        c.call_method0(if origin == "done" {
            "enter_done_view"
        } else {
            "enter_history_view"
        })?;
        find(&c.getattr("entries")?, id)?.map(|(index, _)| index)
    };
    if let Some(index) = row {
        reveal(c, index, false)?;
    } else {
        c.setattr("cursor", 0)?;
    }
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0("_render_view")?,))?;
    trace!("result=()");
    Ok(())
}

/// Export view updates to the existing notes controller.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(reload_blocks, module)?)?;
    module.add_function(wrap_pyfunction!(reload_selection, module)?)?;
    module.add_function(wrap_pyfunction!(focus_note, module)?)?;
    module.add_function(wrap_pyfunction!(refresh_notes, module)?)?;
    module.add_function(wrap_pyfunction!(return_to_note, module)?)?;
    trace!("result=()");
    Ok(())
}
