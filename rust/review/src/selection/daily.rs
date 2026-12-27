//! Coordinate daily overlay visibility and completion marks.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyList},
};

/// Read a timezone-aware timestamp from the application clock.
/// Parameters: clock - datetime class.
/// Returns: local current time.
fn now<'py>(clock: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("clock={clock:?}");
    let result = clock.call_method0("now")?.call_method0("astimezone")?;
    trace!("result={result:?}");
    Ok(result)
}

/// Rebuild the daily overlay while unfinished tasks remain.
/// Parameters: c - controller; clock - datetime class; color - daily color; formatter - display formatter.
/// Returns: None.
#[pyfunction]
fn refresh_daily(c: &Obj, clock: &Obj, color: &Obj, formatter: &Obj) -> PyResult<()> {
    trace!("c=<notes> clock={clock:?} color={color:?} formatter=<display>");
    let overlay = c.getattr("daily_overlay")?;
    if !overlay.is_none() {
        let time = now(clock)?;
        let entries = c.getattr("store")?.call_method0("read_daily_entries")?;
        c.setattr("_daily_entries", &entries)?;
        let items = PyList::empty(c.py());
        let mut pending = false;
        for entry in entries.try_iter()? {
            let entry = entry?;
            let done = entry.call_method1("is_daily_done", (&time,))?;
            pending |= !done.is_truthy()?;
            items.append((entry.getattr("text")?, done))?;
        }
        if pending {
            overlay.call_method1("set_color", (color,))?;
            overlay.call_method1("set_position", ("right",))?;
            overlay.call_method1("update", (formatter.call1((items,))?,))?;
            c.setattr("_daily_box_shown", true)?;
        } else {
            c.call_method0("_hide_daily_box")?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Clear the visibility flag even when the overlay is detached.
/// Parameters: c - controller.
/// Returns: None.
#[pyfunction]
fn hide_daily(c: &Obj) -> PyResult<()> {
    trace!("c=<notes>");
    let overlay = c.getattr("daily_overlay")?;
    if !overlay.is_none() && c.getattr("_daily_box_shown")?.is_truthy()? {
        overlay.call_method0("hide")?;
    }
    c.setattr("_daily_box_shown", false)?;
    trace!("result=()");
    Ok(())
}

/// Resolve a numpad position, ignoring unused slots.
/// Parameters: entries - cached tasks; slot - zero-based position.
/// Returns: matching task if available.
fn daily_slot<'py>(entries: &Obj<'py>, slot: isize) -> PyResult<Option<Obj<'py>>> {
    trace!("entries=<notes> slot={slot}");
    let result = if slot < entries.len()? as isize {
        Some(entries.get_item(slot)?)
    } else {
        None
    };
    trace!(
        "result={}",
        if result.is_some() { "<note>" } else { "None" }
    );
    Ok(result)
}

/// Toggle a daily mark using the same instant for lookup and update.
/// Parameters: c - controller; slot - numpad position; clock - datetime class.
/// Returns: None.
#[pyfunction]
fn mark_daily(c: &Obj, slot: isize, clock: &Obj) -> PyResult<()> {
    trace!("c=<notes> slot={slot} clock={clock:?}");
    if let Some(entry) = daily_slot(&c.getattr("_daily_entries")?, slot)? {
        let time = now(clock)?;
        let done = !entry.call_method1("is_daily_done", (&time,))?.is_truthy()?;
        c.getattr("store")?
            .call_method1("mark_daily_done", (entry.getattr("id")?, done, time))?;
        let kwargs = [
            ("slot", slot.into_pyobject(c.py())?.into_any()),
            ("done", done.into_pyobject(c.py())?.to_owned().into_any()),
        ]
        .into_py_dict(c.py())?;
        c.call_method(
            "log_entry",
            ("notes_mode.py__mark_daily_slot",),
            Some(&kwargs),
        )?;
        c.call_method0("_refresh_daily_box")?;
    }
    trace!("result=()");
    Ok(())
}

/// Register daily overlay operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(refresh_daily, module)?)?;
    module.add_function(wrap_pyfunction!(hide_daily, module)?)?;
    module.add_function(wrap_pyfunction!(mark_daily, module)?)?;
    trace!("result=()");
    Ok(())
}
