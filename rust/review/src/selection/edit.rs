//! Coordinate editing and saving notes across the active and auxiliary stores.
use super::{paste::cursor, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyList},
};

/// Restore an optional local draft after resetting an editor.
/// Parameters: c - controller; editor - buffer; key - draft selector; target - compose controller or note ID.
/// Returns: None.
pub(super) fn restore_draft(c: &Obj, editor: &Obj, key: &str, target: &Obj) -> PyResult<()> {
    trace!("c=<notes> editor=<private> key={key} target=<private>");
    let drafts = c.py().import("builtins")?.getattr("getattr")?.call1((
        c.getattr("store")?,
        "drafts",
        c.py().None(),
    ))?;
    if !drafts.is_none() {
        drafts.call_method(
            "restore",
            (editor,),
            Some(&[(key, target)].into_py_dict(c.py())?),
        )?;
    }
    trace!("result=()");
    Ok(())
}

/// Bind the inline editor to the selected store and stable identity.
/// Parameters: c - controller; history - use the current auxiliary collection.
/// Returns: None.
#[pyfunction]
fn edit_selected(c: &Obj, history: bool) -> PyResult<()> {
    trace!("c=<notes> history={history}");
    if let Some(index) = cursor(c, &c.getattr("notes")?)? {
        let target = if history {
            c.setattr("_editing_store", c.call_method0("_aux_store")?)?;
            c.setattr("_editing_index", index)?;
            c.getattr("entries")?.get_item(index)?
        } else {
            let section = c.call_method0("_cursor_section")?;
            c.setattr(
                "_editing_store",
                c.call_method1("_store_for_section", (section,))?,
            )?;
            c.setattr("_editing_index", c.call_method1("_store_index", (index,))?)?;
            c.call_method1("_entry_at_unified_index", (index,))?
        };
        if !target.is_none() {
            let id = target.getattr("id")?;
            c.setattr("_editing_note_id", &id)?;
            let editor = c.getattr("_editor")?;
            editor.call_method1("reset", (target.getattr("text")?,))?;
            restore_draft(c, &editor, "note_id", &id)?;
            c.setattr("mode", "text_edit")?;
            let fields = PyDict::new(c.py());
            fields.set_item("index", index)?;
            fields.set_item("is_history", history)?;
            c.call_method(
                "log_entry",
                ("notes_mode.py__edit_selected",),
                Some(&fields),
            )?;
            c.getattr("overlay")?
                .call_method1("update", (c.call_method0("_render_view")?,))?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Collect shared metadata for a replacement or insertion.
/// Parameters: c - controller; multiline - include images and multiline mode.
/// Returns: private store keyword arguments.
pub(super) fn metadata<'py>(c: &Obj<'py>, multiline: bool) -> PyResult<Bound<'py, PyDict>> {
    trace!("c=<notes> multiline={multiline}");
    let fields = PyDict::new(c.py());
    if multiline {
        fields.set_item("multiline", true)?;
        fields.set_item("images", c.getattr("_compose_images")?)?;
    }
    for (key, source) in [
        ("deadline", "_deadline_value"),
        ("event_date", "_event_value"),
        ("notify_before", "_notify_before_value"),
        ("notify", "_compose_notify"),
        ("priority", "_compose_priority"),
        ("project", "_compose_project"),
        ("daily", "_compose_daily"),
        ("tags", "_compose_tags"),
        ("agent_harness", "_compose_agent_harness"),
        ("agent_model", "_compose_agent_model"),
        ("agent_effort", "_compose_agent_effort"),
        ("night_mode", "_compose_night_mode"),
        ("cannot_one_agent", "_compose_cannot_one_agent"),
        ("schedule_duration", "_schedule_value"),
    ] {
        fields.set_item(key, c.getattr(source)?)?;
    }
    trace!("result=<metadata>");
    Ok(fields)
}

/// Notify for the newest quick addition in display order.
/// Parameters: c - controller; store - in-progress notes.
/// Returns: None.
fn notify(c: &Obj, store: &Obj) -> PyResult<()> {
    trace!("c=<notes> store=<private>");
    let newest = store.call_method0("read_newest_first")?;
    if newest.is_truthy()? {
        let text = newest.get_item(0)?;
        for entry in store.call_method0("read_entries_sorted")?.try_iter()? {
            let entry = entry?;
            if entry.getattr("text")?.eq(&text)? {
                c.call_method1("_notify_in_progress", (entry,))?;
                break;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Route a new note to the board, active store or in-progress collection.
/// Parameters: c - controller; note - nonblank text; uuid - ID factory.
/// Returns: saved local ID if available.
fn insert<'py>(c: &Obj<'py>, note: &Obj<'py>, uuid: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> note=<private> uuid=<factory>");
    let requested = c.getattr("_todo_quick")?.is_truthy()?;
    let quick = requested && !c.getattr("in_progress_store")?.is_none();
    let store = c.getattr(if quick { "in_progress_store" } else { "store" })?;
    if requested && !quick {
        c.call_method1(
            "log_entry",
            ("notes_mode.py__save_compose_in_progress_unavailable",),
        )?;
    }
    if !quick && c.call_method1("_trello_push_note", (note,))?.is_truthy()? {
        c.setattr("_compose_images", PyList::empty(c.py()))?;
        trace!("result=None");
        return Ok(None);
    }
    let id = uuid.call0()?.str()?.into_any();
    let fields = metadata(c, true)?;
    fields.set_item("note_id", &id)?;
    fields.set_item("pinned", c.getattr("_compose_pinned")?)?;
    let added = store
        .call_method("add", (note,), Some(&fields))?
        .is_truthy()?;
    if quick && added {
        notify(c, &store)?;
    }
    trace!("result={}", if added { "<id>" } else { "None" });
    Ok(added.then_some(id))
}

/// Persist a draft and keep the original collection open after replacement.
/// Parameters: c - controller; note - editor buffer; send - prepare an agent handoff; uuid - ID factory.
/// Returns: stable ID for the requested handoff, otherwise None.
#[pyfunction]
fn save_compose<'py>(
    c: &Obj<'py>,
    note: &Obj<'py>,
    send: bool,
    uuid: &Obj<'py>,
) -> PyResult<Option<Obj<'py>>> {
    trace!("c=<notes> note=<private> send={send} uuid=<factory>");
    let store = c.getattr("_editing_store")?;
    let index = c.getattr("_editing_index")?;
    let mut handoff = None;
    let mut restored = false;
    if note.call_method0("strip")?.is_truthy()? {
        if !store.is_none() && !index.is_none() {
            let edited = store.call_method(
                "update_text_and_metadata_at",
                (index, note),
                Some(&metadata(c, true)?),
            )?;
            if !edited.is_none() {
                let id = edited.getattr("id")?;
                c.setattr("_compose_images", PyList::empty(c.py()))?;
                c.call_method1("_return_to_edited_view", (store, &id))?;
                restored = true;
                handoff = send.then_some(id);
            }
        } else if c.getattr("_brain_dump")?.is_truthy()? {
            c.call_method1("_save_brain_dump", (note,))?;
            c.setattr("_compose_images", PyList::empty(c.py()))?;
        } else if let Some(id) = insert(c, note, uuid)? {
            c.setattr("_compose_images", PyList::empty(c.py()))?;
            handoff = send.then_some(id);
        }
    }
    if !restored && handoff.is_none() {
        c.call_method0("reset")?;
    }
    trace!("result={}", if handoff.is_some() { "<id>" } else { "None" });
    Ok(handoff)
}

/// Register editor operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(edit_selected, module)?)?;
    module.add_function(wrap_pyfunction!(save_compose, module)?)?;
    trace!("result=()");
    Ok(())
}
