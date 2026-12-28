//! ACC session picker. Thread scheduling remains with the keyboard controller.
use super::{find, input::swallowed, Obj, BLOCKS};
use pyo3::{
    prelude::*,
    types::{PyDict, PyTuple},
};
mod display;
mod worker;

/// Read the current completion map before the first poll or after updates.
/// Parameters: c - notes controller.
/// Returns: map of note IDs to completion information.
fn alerts<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    if c.hasattr("_acc_completion_alerts")? {
        c.getattr("_acc_completion_alerts")
    } else {
        Ok(PyDict::new(c.py()).into_any())
    }
}

/// Determine whether a changed row is currently visible.
/// Parameters: c - notes controller.
/// Returns: active notes view state.
fn visible(c: &Obj) -> PyResult<bool> {
    Ok(c.getattr("active")?.is_truthy()?
        && c.getattr("mode")?.eq("view")?
        && c.getattr("list_kind")?.eq("active")?)
}

/// Repaint the current picker or view via its overridable renderer.
/// Parameters: c - controller; picker - true for the session picker.
/// Returns: None.
fn paint(c: &Obj, picker: bool) -> PyResult<()> {
    let render = if picker {
        "_render_acc_binding_picker"
    } else {
        "_render_view"
    };
    c.getattr("overlay")?
        .call_method1("update", (c.call_method0(render)?,))?;
    Ok(())
}

/// Reject shortcuts while a conflicting interaction owns the input.
/// Parameters: c - controller.
/// Returns: whether a binding action may run.
fn available(c: &Obj) -> PyResult<bool> {
    for field in [
        "_chain_pick",
        "_date_editor_popup",
        "_pending_delete",
        "_pending_project_delete",
        "_pending_project_merge",
        "_pending_paste",
    ] {
        if !c.getattr(field)?.is_none() {
            return Ok(false);
        }
    }
    Ok(!c.getattr("_external_edit_in_progress")?.is_truthy()?
        && !c.call_method0("_text_entry_active")?.is_truthy()?)
}

/// Handle binding shortcuts and delegate unrelated keys to the normal handler.
/// Parameters: c - controller; api - callbacks; event - input; shift - Shift; ctrl - Control; alt - Alt; meta - Super.
/// Returns: consumed decision or None to continue routing.
#[pyfunction]
fn acc_route<'py>(
    c: &Obj<'py>,
    api: &Obj,
    event: &Obj<'py>,
    shift: bool,
    ctrl: bool,
    alt: bool,
    meta: bool,
) -> PyResult<Option<Obj<'py>>> {
    if !c.getattr("active")?.is_truthy()?
        || !event
            .getattr("type")?
            .eq(api.getattr("ecodes")?.getattr("EV_KEY")?)?
    {
        return Ok(None);
    }
    let value = event.getattr("value")?.extract::<i32>()?;
    if !matches!(value, 1 | 2) {
        return Ok(None);
    }
    let code = event.getattr("code")?;
    if c.getattr("mode")?.eq("acc_session_binding")?
        && !code.eq(api.getattr("notes_keymap")?.getattr("HELP_KEYCODE")?)?
    {
        return c
            .call_method1("_handle_acc_binding_key", (event,))
            .map(Some);
    }
    if value != 1 || alt || meta || !visible(c)? {
        return Ok(None);
    }
    let bind = ctrl && shift && code.eq(api.getattr("ACC_SESSION_BIND_KEYCODE")?)?;
    let dismiss = !ctrl && !shift && code.eq(api.getattr("ACC_COMPLETION_DISMISS_KEYCODE")?)?;
    if !(bind || dismiss) || !available(c)? {
        return Ok(None);
    }
    if bind {
        return c.call_method0("_open_acc_binding_picker").map(Some);
    }
    let entry = focused(c)?;
    if !entry.is_none() && c.hasattr("_acc_completion_poller")? {
        let poller = c.getattr("_acc_completion_poller")?;
        let id = entry.getattr("id")?;
        if !poller.is_none() && alerts(c)?.contains(&id)? {
            queue(c, &poller.getattr("acknowledge")?, [id])?;
            return swallowed(c).map(Some);
        }
    }
    Ok(None)
}

/// Resolve the highlighted row in the combined list.
/// Parameters: c - controller.
/// Returns: note or None.
fn focused<'py>(c: &Obj<'py>) -> PyResult<Obj<'py>> {
    c.call_method1("_entry_at_unified_index", (c.getattr("cursor")?,))
}

/// Schedule a captured action with the injected runner.
/// Parameters: c - controller; callback - worker action; args - captured values.
/// Returns: None.
fn queue<'py>(
    c: &Obj<'py>,
    callback: &Obj<'py>,
    args: impl IntoIterator<Item = Obj<'py>>,
) -> PyResult<()> {
    let params = PyTuple::new(
        c.py(),
        std::iter::once(callback.clone())
            .chain(args)
            .collect::<Vec<_>>(),
    )?;
    let run = c
        .py()
        .import("functools")?
        .call_method1("partial", params)?;
    c.call_method1("_session_open_thread_runner", (run,))?;
    Ok(())
}

/// Copy the three identifiers in decreasing order of specificity.
/// Parameters: entry - bound note.
/// Returns: session, tmux and tracker IDs.
fn current<'py>(entry: &Obj<'py>) -> PyResult<Obj<'py>> {
    Ok((
        entry.getattr("watched_acc_session_id")?,
        entry.getattr("watched_acc_tmux_name")?,
        entry.getattr("watched_acc_key")?,
    )
        .into_pyobject(entry.py())?
        .into_any())
}

/// Publish an empty picker before requesting discovery.
/// Parameters: c - controller; api - callback module.
/// Returns: consumed decision.
#[pyfunction]
fn acc_open<'py>(c: &Obj<'py>, api: &Obj) -> PyResult<Obj<'py>> {
    let entry = focused(c)?;
    if !entry.is_none() {
        if !c.hasattr("_acc_binding_save_lock")? {
            c.setattr(
                "_acc_binding_save_lock",
                api.getattr("threading")?.call_method0("Lock")?,
            )?;
            c.setattr("_acc_binding_save_generation", PyDict::new(c.py()))?;
        }
        let pending = PyDict::new(c.py());
        pending.set_item("note_id", entry.getattr("id")?)?;
        pending.set_item("store", c.call_method0("_active_store_for_cursor")?)?;
        pending.set_item("candidates", PyTuple::empty(c.py()))?;
        pending.set_item("cursor", 0)?;
        pending.set_item("loading", true)?;
        pending.set_item("current", current(&entry)?)?;
        c.setattr("_acc_binding_picker", &pending)?;
        c.setattr("mode", "acc_session_binding")?;
        paint(c, true)?;
        queue(
            c,
            &c.getattr("_load_acc_binding_candidates")?,
            [pending.into_any()],
        )?;
    }
    swallowed(c)
}

/// Advance the per-note save version before starting the worker.
/// Parameters: c - controller; pending - picker; chosen - session.
/// Returns: None.
fn save<'py>(c: &Obj<'py>, pending: &Obj<'py>, chosen: Obj<'py>) -> PyResult<()> {
    let versions = c.getattr("_acc_binding_save_generation")?;
    let id = pending.get_item("note_id")?;
    let next = versions.call_method1("get", (&id, 0))?.extract::<usize>()? + 1;
    versions.set_item(id, next)?;
    queue(
        c,
        &c.getattr("_save_acc_binding")?,
        [
            pending.clone(),
            chosen,
            next.into_pyobject(c.py())?.into_any(),
        ],
    )
}

/// Navigate, close or save the active picker.
/// Parameters: c - controller; keys - key codes; event - keyboard input.
/// Returns: consumed decision.
#[pyfunction]
fn acc_key<'py>(c: &Obj<'py>, keys: &Obj, event: &Obj) -> PyResult<Obj<'py>> {
    let pending = c.getattr("_acc_binding_picker")?;
    let rows = pending.get_item("candidates")?;
    let code = event.getattr("code")?;
    let key = |name: &str| code.eq(keys.getattr(name)?);
    let len = rows.len()?;
    let up = key("KEY_UP")?;
    if len > 0 && (up || key("KEY_DOWN")?) {
        let index = pending.get_item("cursor")?.extract::<usize>()?;
        pending.set_item("cursor", (index + if up { len - 1 } else { 1 }) % len)?;
        paint(c, true)?;
    } else {
        let cancel = key("KEY_ESC")? || key("KEY_LEFT")? || key("KEY_BACKSPACE")?;
        let accept =
            event.getattr("value")?.eq(1)? && len > 0 && (key("KEY_ENTER")? || key("KEY_KPENTER")?);
        if cancel || accept {
            let chosen = if cancel {
                None
            } else {
                Some(rows.get_item(pending.get_item("cursor")?)?)
            };
            c.setattr("_acc_binding_picker", c.py().None())?;
            c.setattr("mode", "view")?;
            paint(c, false)?;
            if let Some(chosen) = chosen {
                save(c, &pending, chosen)?;
            }
        }
    }
    swallowed(c)
}

/// Register ACC callbacks in the review extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    macro_rules! add{($($name:path),+)=>{$(module.add_function(wrap_pyfunction!($name,module)?)?;)+}}
    add!(
        acc_route,
        acc_open,
        acc_key,
        worker::acc_update,
        worker::acc_drain,
        worker::acc_load,
        worker::acc_save,
        display::acc_row,
        display::acc_order,
        display::acc_promote,
        display::acc_picker
    );
    Ok(())
}
