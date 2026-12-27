//! Prepare live or archived paste actions and update marks.
use super::{note_rows, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PySet, PyString},
};

/// Clamp the cursor to the last surviving row.
/// Parameters: c - notes controller; notes - visible text list.
/// Returns: row index, absent when empty.
pub(super) fn cursor(c: &Obj, notes: &Obj) -> PyResult<Option<isize>> {
    trace!("c=<notes> notes=<private>");
    let count = notes.len()?;
    let result = if count == 0 {
        None
    } else {
        Some(
            c.getattr("cursor")?
                .extract::<isize>()?
                .min(count as isize - 1),
        )
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Toggle a single mark and commit any pending Shift selection.
/// Parameters: c - notes controller.
/// Returns: None.
#[pyfunction]
fn toggle_mark(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        let entry = c.call_method1("_entry_at_unified_index", (index,))?;
        if !entry.is_none() {
            let id = entry.getattr("id")?;
            let kwargs = [("note_id", &id)].into_py_dict(c.py())?;
            if c.call_method0("_cursor_section")?.eq("scheduled")? {
                c.getattr("logger")?.call_method(
                    "info",
                    ("notes_mode.py:scheduled_multi_select_noop",),
                    Some(&kwargs),
                )?;
            } else {
                c.setattr("_shift_select_anchor", c.py().None())?;
                c.setattr("_shift_range_ids", PySet::empty(c.py())?)?;
                let marks = c.getattr("_marked_ids")?;
                let op = if marks.contains(&id)? {
                    "discard"
                } else {
                    "add"
                };
                marks.call_method1(op, (&id,))?;
                c.call_method("log_entry", ("notes_mode.py__toggle_mark",), Some(&kwargs))?;
                c.call_method0("_move_down")?;
                c.setattr("expanded", false)?;
                c.getattr("overlay")?
                    .call_method1("update", (c.call_method0("_render_view")?,))?;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Acknowledge, finish or archive a single selected note.
/// Parameters: c - notes controller; index - display row; entry - current note; keep - preserve active row.
/// Returns: None.
fn consume_one(c: &Obj, index: isize, entry: &Obj, keep: bool) -> PyResult<()> {
    trace!("c=<notes> index={index} entry=<private> keep={keep}");
    let section = c.call_method0("_cursor_section")?;
    let source = c.call_method1("_store_for_section", (section,))?;
    if keep {
        source.call_method1(
            "acknowledge_notification_at",
            (c.call_method1("_store_index", (index,))?,),
        )?;
    } else if !c.getattr("done_store")?.is_none() {
        let cap = c.getattr("done_store")?.getattr("max_entries")?;
        let kwargs = [("target_cap", cap)].into_py_dict(c.py())?;
        let moved = source.call_method(
            "move_at_to",
            (c.call_method1("_store_index", (index,))?, "done_notes"),
            Some(&kwargs),
        )?;
        if !moved.is_none() {
            c.call_method1("_deactivate_linked_session", (moved.getattr("id")?,))?;
        }
    } else if !c.call_method1("_archive_active_at", (index,))?.is_none() && !entry.is_none() {
        c.call_method1("_deactivate_linked_session", (entry.getattr("id")?,))?;
    }
    trace!("result=()");
    Ok(())
}

/// Resolve the text before moving notes and resetting the overlay.
/// Parameters: c - notes controller; notes - visible text list; index - current row; history - use archive; keep - preserve active notes.
/// Returns: paste description and text.
fn content<'py>(
    c: &Obj<'py>,
    notes: &Obj<'py>,
    index: isize,
    history: bool,
    keep: bool,
) -> PyResult<(&'static str, Obj<'py>)> {
    trace!("c=<notes> notes=<private> index={index} history={history} keep={keep}");
    let py = c.py();
    let kwargs = PyDict::new(py);
    if !history {
        let (marked, ids, _) = note_rows(c, true)?;
        if !marked.is_empty() {
            let texts = marked
                .into_iter()
                .map(|row| notes.get_item(row))
                .collect::<PyResult<Vec<_>>>()?;
            let text = PyString::new(py, "\n\n").call_method1("join", (texts,))?;
            kwargs.set_item("count", ids.len())?;
            kwargs.set_item("keep", keep)?;
            c.call_method("log_entry", ("notes_mode.py__select_multi",), Some(&kwargs))?;
            kwargs.del_item("count")?;
            c.call_method("_consume_marked", (ids,), Some(&kwargs))?;
            trace!("result=(Paste selected notes,<private>)");
            return Ok(("Paste selected notes", text));
        }
    }
    let text = notes.get_item(index)?;
    kwargs.set_item("index", index)?;
    kwargs.set_item("text", &text)?;
    let description = if history {
        c.call_method(
            "log_entry",
            ("notes_mode.py__select_history",),
            Some(&kwargs),
        )?;
        if c.getattr("list_kind")?.eq("history")? && !c.getattr("history_store")?.is_none() {
            c.getattr("history_store")?
                .call_method1("touch_at", (index,))?;
        }
        "Paste archived note"
    } else {
        let entry = c.call_method1("_entry_at_unified_index", (index,))?;
        kwargs.set_item("keep", keep)?;
        c.call_method("log_entry", ("notes_mode.py__select",), Some(&kwargs))?;
        consume_one(c, index, &entry, keep)?;
        "Paste selected note"
    };
    trace!("result=({description},<private>)");
    Ok((description, text))
}

/// Build a paste binding only when the selection is available and permitted.
/// Parameters: c - controller; binding - binding constructor; history - archive mode; keep - keep active rows.
/// Returns: route decision with an optional paste binding.
#[pyfunction]
fn paste_notes<'py>(
    c: &Obj<'py>,
    binding: &Obj<'py>,
    history: bool,
    keep: bool,
) -> PyResult<(bool, Option<Obj<'py>>, Option<Obj<'py>>)> {
    trace!("c=<notes> binding=<constructor> history={history} keep={keep}");
    let notes = c.getattr("notes")?;
    let Some(index) = cursor(c, &notes)? else {
        trace!("result=(false,None,None)");
        return Ok((false, None, None));
    };
    if c.call_method0("_paste_blocked")?.is_truthy()? {
        trace!("result=(true,None,None)");
        return Ok((true, None, None));
    }
    let (description, text) = content(c, &notes, index, history, keep)?;
    c.call_method0("reset")?;
    let args = [
        ("sequence", ""),
        ("action", "paste_command"),
        ("description", description),
    ]
    .into_py_dict(c.py())?;
    args.set_item("command", text)?;
    args.set_item("append_enter", false)?;
    let action = binding.call((), Some(&args))?;
    trace!("result=(false,<private>,None)");
    Ok((false, Some(action), None))
}

/// Register keyboard actions for active and archived notes.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(toggle_mark, module)?)?;
    module.add_function(wrap_pyfunction!(paste_notes, module)?)?;
    trace!("result=()");
    Ok(())
}
