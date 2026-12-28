//! Bridge the injected ACC sources, worker queue and event loop.
use super::*;

/// Notify the input loop of an updated binding or alert.
/// Parameters: c - controller.
/// Returns: None.
fn wake(c: &Obj) -> PyResult<()> {
    let callback = c.getattr("_external_edit_wakeup")?;
    if !callback.is_none() {
        callback.call0()?;
    }
    Ok(())
}

/// Publish changed alerts and request flashing while visible.
/// Parameters: c - controller; incoming - new alerts.
/// Returns: None.
#[pyfunction]
pub(super) fn acc_update(c: &Obj, incoming: &Obj) -> PyResult<()> {
    let changed = alerts(c)?.ne(incoming)?;
    if changed {
        c.setattr(
            "_acc_completion_alerts",
            c.py()
                .import("builtins")?
                .call_method1("dict", (incoming,))?,
        )?
    }
    if changed || (incoming.is_truthy()? && visible(c)?) {
        c.setattr("_acc_completion_refresh_pending", true)?;
        wake(c)?;
    }
    Ok(())
}

/// Apply a persisted binding to every visible copy of a note.
/// Parameters: c - controller; replace - dataclass copier; change - ID and session.
/// Returns: None.
fn refresh(c: &Obj, replace: &Obj, change: &Obj) -> PyResult<()> {
    let id = change.get_item(0)?;
    let chosen = change.get_item(1)?;
    let kw = PyDict::new(c.py());
    for (field, key) in [
        ("watched_acc_session_id", "session_id"),
        ("watched_acc_tmux_name", "tmux_name"),
        ("watched_acc_session_name", "name"),
        ("watched_acc_key", "key"),
    ] {
        kw.set_item(field, chosen.getattr(key)?)?;
    }
    for (name, _) in BLOCKS {
        let rows = c.getattr(name)?;
        for (i, row) in rows.try_iter()?.enumerate() {
            let row = row?;
            if row.getattr("id")?.eq(&id)? {
                rows.set_item(i, replace.call((row,), Some(&kw))?)?;
            }
        }
    }
    c.call_method0("_sync_combined_notes")?;
    Ok(())
}

/// Drain pending refreshes on the input thread.
/// Parameters: c - controller; replace - dataclass copier.
/// Returns: None.
#[pyfunction]
pub(super) fn acc_drain(c: &Obj, replace: &Obj) -> PyResult<()> {
    if c.hasattr("_acc_binding_refresh_pending")? {
        let change = c.getattr("_acc_binding_refresh_pending")?;
        if !change.is_none() {
            c.setattr("_acc_binding_refresh_pending", c.py().None())?;
            refresh(c, replace, &change)?;
            if visible(c)? {
                paint(c, false)?
            }
        }
    }
    if c.hasattr("_acc_completion_refresh_pending")?
        && c.getattr("_acc_completion_refresh_pending")?.is_truthy()?
    {
        c.setattr("_acc_completion_refresh_pending", false)?;
        if visible(c)? {
            paint(c, false)?
        }
    }
    Ok(())
}

/// Read the taskbar first and fall back to the snapshot and registry.
/// Parameters: api - injected ACC readers and parsers.
/// Returns: parsed sessions.
fn read<'py>(api: &Obj<'py>) -> PyResult<Obj<'py>> {
    let payload = api.call_method0("read_taskbar_payload")?;
    if payload.is_none() {
        api.call_method1(
            "parse_session_candidates",
            (
                api.call_method0("read_published_snapshot")?,
                api.call_method0("read_session_registry")?,
            ),
        )
    } else {
        api.call_method1("parse_taskbar_candidates", (payload,))
    }
}

/// Enrich session labels from their linked notes.
/// Parameters: c - controller; api - callbacks; rows - sessions.
/// Returns: immutable candidate list.
fn enrich<'py>(c: &Obj<'py>, api: &Obj<'py>, rows: &Obj<'py>) -> PyResult<Bound<'py, PyTuple>> {
    let sources = PyDict::new(c.py());
    for index in [2, 0, 1, 3] {
        let store = c.getattr(BLOCKS[index].1)?;
        if !store.is_none() {
            for row in store.call_method0("read_entries_sorted")?.try_iter()? {
                let row = row?;
                sources.set_item(row.getattr("id")?, row)?;
            }
        }
    }
    let mut result = Vec::new();
    for row in rows.try_iter()? {
        let row = row?;
        if let Some(source) = sources.get_item(row.getattr("note_id")?)? {
            let kw = PyDict::new(c.py());
            for (field, key) in [
                ("priority", "priority"),
                ("effort", "agent_effort"),
                ("model", "agent_model"),
                ("harness", "agent_harness"),
            ] {
                if field == "model" && row.getattr(field)?.is_truthy()? {
                    continue;
                }
                kw.set_item(
                    field,
                    source
                        .getattr(key)?
                        .extract::<Option<String>>()?
                        .unwrap_or_default(),
                )?;
            }
            kw.set_item(
                "note_text",
                source
                    .getattr("text")?
                    .call_method1("split", ("\n", 1))?
                    .get_item(0)?,
            )?;
            result.push(api.call_method("replace", (row,), Some(&kw))?);
        } else {
            result.push(row)
        }
    }
    PyTuple::new(c.py(), result)
}

/// Populate the original picker only while it is still active.
/// Parameters: c - controller; api - callbacks; pending - picker identity.
/// Returns: None.
#[pyfunction]
pub(super) fn acc_load<'py>(c: &Obj<'py>, api: &Obj<'py>, pending: &Obj) -> PyResult<()> {
    let rows = enrich(c, api, &read(api)?)?;
    let entries = pending
        .get_item("store")?
        .call_method0("read_entries_sorted")?;
    if let Some((_, note)) = find(&entries, &pending.get_item("note_id")?)? {
        pending.set_item("current", current(&note)?)?;
    }
    if c.getattr("active")?.is_truthy()? && c.getattr("_acc_binding_picker")?.is(pending) {
        pending.set_item("candidates", rows)?;
        pending.set_item("loading", false)?;
        if c.getattr("mode")?.eq("acc_session_binding")? {
            paint(c, true)?
        }
    }
    Ok(())
}

/// Persist the latest choice under the caller's lock.
/// Parameters: c - controller; pending - picker; chosen - session; generation - selection version.
/// Returns: None.
#[pyfunction]
pub(super) fn acc_save(c: &Obj, pending: &Obj, chosen: &Obj, generation: usize) -> PyResult<()> {
    let id = pending.get_item("note_id")?;
    let latest = c
        .getattr("_acc_binding_save_generation")?
        .call_method1("get", (&id,))?;
    if latest.eq(generation)?
        && pending
            .get_item("store")?
            .call_method1(
                "set_watched_acc_session_by_id",
                (
                    &id,
                    chosen.getattr("session_id")?,
                    chosen.getattr("tmux_name")?,
                    chosen.getattr("name")?,
                    chosen.getattr("key")?,
                ),
            )?
            .is_truthy()?
    {
        c.setattr("_acc_binding_refresh_pending", (id, chosen))?;
        wake(c)?;
    }
    Ok(())
}
