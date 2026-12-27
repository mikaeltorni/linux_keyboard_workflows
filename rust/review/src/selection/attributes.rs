//! Resolve cursor, marked-note and hold-to-sweep edits through the same store operations.
use super::{dates::selected, find, screens::paint, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList},
};
mod marked;

/// Check the selected note's project override before changing its individual mark.
/// Parameters: c - notes controller; row - target note.
/// Returns: whether the project enforces the mark.
fn blocked(c: &Obj, row: &Obj) -> PyResult<bool> {
    trace!("c=<controller> row=<note>");
    let result = c
        .call_method1("_project_cannot_one_agent", (row.getattr("project")?,))?
        .is_truthy()?;
    trace!("result={result}");
    Ok(result)
}

/// Resolve the target setting for the current press.
/// Parameters: row - current note; kind - attribute; arg - requested priority or ordered chronotypes.
/// Returns: new note attribute, including None when clearing a setting.
fn next_value<'py>(row: &Obj<'py>, kind: &str, arg: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("row=<note> kind={kind} arg=<setting>");
    let py = row.py();
    let value = match kind {
        "priority" => {
            if row.getattr(kind)?.eq(arg)? {
                py.None().into_bound(py)
            } else {
                arg.clone()
            }
        }
        "chronotype" => {
            let current = row.getattr(kind)?;
            let index = if arg.contains(&current)? {
                arg.call_method1("index", (current,))?.extract::<usize>()? + 1
            } else {
                0
            };
            if index == arg.len()? {
                py.None().into_bound(py)
            } else {
                arg.get_item(index)?
            }
        }
        _ => {
            let field = match kind {
                "bell" => "notify",
                "bench" => "benched",
                _ => kind,
            };
            (!row.getattr(field)?.is_truthy()?)
                .into_pyobject(py)?
                .to_owned()
                .into_any()
        }
    };
    trace!("result=<setting>");
    Ok(value)
}

/// Report the selected note's updated attribute through the controller callback.
/// Parameters: c - controller; kind - attribute; id - note identifier; value - requested state.
/// Returns: None.
fn report(c: &Obj, kind: &str, id: &Obj, value: &Obj) -> PyResult<()> {
    trace!("c=<controller> kind={kind} id=<private> value=<setting>");
    let (event, key) = match kind {
        "priority" => ("set_selected_priority", "priority"),
        "chronotype" => ("cycle_selected_chronotype", "chronotype"),
        "cannot_one_agent" => ("toggle_selected_cannot_one_agent", "cannot_one_agent"),
        "bench" => ("toggle_selected_bench", "benched"),
        _ => {
            trace!("result=()");
            return Ok(());
        }
    };
    let args = [("note_id", id), (key, value)].into_py_dict(c.py())?;
    c.call_method(
        "log_entry",
        (format!("notes_mode.py__{event}"),),
        Some(&args),
    )?;
    trace!("result=()");
    Ok(())
}

/// Apply one selection change and arm a held key only after checking the project default.
/// Parameters: c - controller; kind - selected attribute; arg - priority or band choices; sweep - optional key code.
/// Returns: whether the caller should show the project override warning.
#[pyfunction]
fn edit_attribute(c: &Obj, kind: &str, arg: &Obj, sweep: &Obj) -> PyResult<bool> {
    trace!("c=<notes> kind={kind} arg=<setting> sweep=<key>");
    let Some((row, i)) = selected(c)? else {
        trace!("result=false");
        return Ok(false);
    };
    let source = c.call_method0("_active_store_for_cursor")?;
    if source.is_none() && matches!(kind, "chronotype" | "bench") {
        trace!("result=false");
        return Ok(false);
    }
    let value = next_value(&row, kind, arg)?;
    let Some(action) = marked::mutation(c, &row, kind, &value)? else {
        let denied = kind == "cannot_one_agent";
        trace!("result={denied}");
        return Ok(denied);
    };
    let id = row.getattr("id")?;
    if kind != "cannot_one_agent" {
        report(c, kind, &id, &value)?;
    }
    if !sweep.is_none() {
        source.call_method0("begin_sync_batch")?;
        c.setattr("_sweep_batch_open", true)?;
    }
    marked::write(
        &source,
        c.call_method1("_store_index", (i,))?.extract()?,
        action,
        &value,
    )?;
    if kind == "bench" {
        if value.is_truthy()? {
            c.call_method1("_close_selected_bench_window", (&id,))?;
        }
    } else {
        let kw = [("skip_id", &id)].into_py_dict(c.py())?;
        c.call_method("_apply_to_marked", (kind, &value), Some(&kw))?;
    }
    if !sweep.is_none() {
        c.setattr("_sweep_code", sweep)?;
        c.setattr("_sweep_action", (kind, &value))?;
    }
    if kind == "cannot_one_agent" {
        report(c, kind, &id, &value)?;
    }
    if matches!(kind, "bell" | "priority")
        || (kind == "bench" && value.is_truthy()? && !c.getattr("bench_revealed")?.is_truthy()?)
    {
        c.call_method0("_reload_preserving_selection")?;
    } else {
        c.call_method1("_reload_active_selection", (id,))?;
    }
    paint(c, "view")?;
    trace!("result=false");
    Ok(false)
}

/// Filter hidden tasks while counting them across all sections.
/// Parameters: c - controller; entries - ordered notes for one section.
/// Returns: original list when revealed, otherwise only unbenched entries.
#[pyfunction]
fn visible_notes<'py>(c: &Obj<'py>, entries: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("c=<controller> entries=<private>");
    let visible = PyList::empty(c.py());
    for row in entries.try_iter()? {
        let row = row?;
        if !row.getattr("benched")?.is_truthy()? {
            visible.append(row)?;
        }
    }
    let count = entries.len()? - visible.len();
    c.setattr(
        "_benched_total",
        c.getattr("_benched_total")?.extract::<usize>()? + count,
    )?;
    let result = if c.getattr("bench_revealed")?.is_truthy()? {
        entries.clone()
    } else {
        c.setattr(
            "_benched_hidden",
            c.getattr("_benched_hidden")?.extract::<usize>()? + count,
        )?;
        visible.into_any()
    };
    trace!("result=<private notes>");
    Ok(result)
}

/// Install controller attribute operations.
/// Parameters: module - keyboard review module.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(edit_attribute, module)?)?;
    module.add_function(wrap_pyfunction!(visible_notes, module)?)?;
    module.add_function(wrap_pyfunction!(marked::apply_marked, module)?)?;
    module.add_function(wrap_pyfunction!(marked::sweep_attribute, module)?)?;
    trace!("result=()");
    Ok(())
}
