//! Select a dated row and initialize the appropriate popup.
use super::{paste::cursor, Obj};
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict},
};

/// Resolve the current row, tolerating an empty collection or a separator.
/// Parameters: c - notes controller.
/// Returns: current entry and its unified position, when editable.
pub(super) fn selected<'py>(c: &Obj<'py>) -> PyResult<Option<(Obj<'py>, isize)>> {
    trace!("c=<notes>");
    if let Some(i) = cursor(c, &c.getattr("notes")?)? {
        let row = c.call_method1("_entry_at_unified_index", (i,))?;
        if !row.is_none() {
            trace!("result=(<note>,{i})");
            return Ok(Some((row, i)));
        }
    }
    trace!("result=None");
    Ok(None)
}

/// Compute the one-hour default in absolute or relative time.
/// Parameters: api - screen facade with local clock; absolute - use a date.
/// Returns: a duration or local date rounded down to the minute.
fn default_time<'py>(api: &Obj<'py>, absolute: bool) -> PyResult<Obj<'py>> {
    trace!("api=<screens> absolute={absolute}");
    let py = api.py();
    let hour = api
        .getattr("timedelta")?
        .call((), Some(&[("hours", 1)].into_py_dict(py)?))?;
    let result = if absolute {
        api.getattr("datetime")?
            .call_method0("now")?
            .call_method0("astimezone")?
            .call_method1("__add__", (hour,))?
            .call_method(
                "replace",
                (),
                Some(&[("second", 0), ("microsecond", 0)].into_py_dict(py)?),
            )?
    } else {
        hour
    };
    trace!("result=<time>");
    Ok(result)
}

/// Initialize a popup and arm reminders even when the offset already exists.
/// Parameters: c - controller; api - screen facade; mode - popup kind; row - target note; i - unified position.
/// Returns: the popup key decision.
fn popup<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    mode: &str,
    row: &Obj<'py>,
    i: isize,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<screens> mode={mode} row=<note> i={i}");
    let (field, getter, absolute) = match mode {
        "deadline" => ("deadline", "deadline_datetime", true),
        "event" => ("event_date", "event_date_datetime", true),
        "schedule" => ("schedule", "schedule_duration_value", false),
        "notify_before" => ("notify_before", "notify_before_duration", false),
        _ => return Err(pyo3::exceptions::PyValueError::new_err("unknown popup")),
    };
    let mut value = row.call_method0(getter)?;
    let store = c.call_method0("_active_store_for_cursor")?;
    let id = row.getattr("id")?;
    if value.is_none() || mode == "notify_before" {
        if value.is_none() {
            value = default_time(api, absolute)?;
        }
        store.call_method1(
            format!("update_{field}_at").as_str(),
            (c.call_method1("_store_index", (i,))?, &value),
        )?;
        if mode == "schedule" {
            c.call_method1("_sync_schedule_collection", (&id,))?;
        }
        c.call_method1("_reload_active_selection", (&id,))?;
    }
    c.setattr("mode", mode)?;
    c.setattr(format!("_{mode}_field").as_str(), 0)?;
    c.setattr(format!("_{mode}_value").as_str(), &value)?;
    let details = PyDict::new(c.py());
    details.set_item("note_id", &id)?;
    if mode == "event" {
        c.setattr("_recurrence_window_pending", false)?;
        c.setattr("_event_end_value", row.call_method0("event_end_datetime")?)?;
        c.setattr("_event_editing_end", false)?;
        details.set_item("event_end", row.getattr("event_end")?)?;
    }
    c.setattr("_inline_edit_help_visible", false)?;
    if absolute {
        details.set_item(field, value.call_method0("isoformat")?)?;
    } else {
        details.set_item(field, value.str()?)?;
    }
    c.getattr("logger")?.call_method(
        "info",
        (format!("notes_mode.py:enter_{mode}"),),
        Some(&details),
    )?;
    let args = PyDict::new(c.py());
    args.set_item("origin", "view")?;
    args.set_item("note_id", id)?;
    let result = c.call_method("_open_date_editor_popup", (mode,), Some(&args))?;
    trace!("result=<decision>");
    Ok(result)
}

/// Route a date command to an explicit or selected target.
/// Parameters: c - controller; api - screen facade; mode - editor kind; target - optional note; index - optional position.
/// Returns: key decision, swallowing the key for a missing selection.
#[pyfunction(signature=(c,api,mode,target=None,index=None))]
fn date_editor<'py>(
    c: &Obj<'py>,
    api: &Obj<'py>,
    mode: &str,
    target: Option<Obj<'py>>,
    index: Option<isize>,
) -> PyResult<Obj<'py>> {
    trace!("c=<notes> api=<screens> mode={mode} target=<private> index={index:?}");
    let selection = match target.zip(index) {
        Some(pair) => Some(pair),
        None => selected(c)?,
    };
    let Some((row, i)) = selection else {
        let result = (false, c.py().None(), c.py().None())
            .into_pyobject(c.py())?
            .into_any();
        trace!("result=(False,None,None)");
        return Ok(result);
    };
    let result = if mode == "time" {
        let method = if row.call_method0("event_date_datetime")?.is_none() {
            "_enter_deadline_editor"
        } else {
            "_enter_notify_before_editor"
        };
        c.call_method1(method, (row, i))?
    } else {
        popup(c, api, mode, &row, i)?
    };
    trace!("result=<decision>");
    Ok(result)
}

/// Open the calendar at the earliest plain event or current month.
/// Parameters: c - controller; api - clock facade.
/// Returns: None.
#[pyfunction]
fn calendar_month(c: &Obj, api: &Obj) -> PyResult<()> {
    trace!("c=<notes> api=<screens>");
    let mut first = None;
    for event in c
        .getattr("store")?
        .call_method0("read_events")?
        .try_iter()?
    {
        let event = event?;
        if !event.call_method0("is_recurring")?.is_truthy()? {
            first = Some(event.call_method0("event_date_datetime")?);
            break;
        }
    }
    let date = match first {
        Some(date) => date,
        None => api.getattr("datetime")?.call_method0("now")?,
    }
    .call_method0("astimezone")?;
    c.setattr("_calendar_year", date.getattr("year")?)?;
    c.setattr("_calendar_month", date.getattr("month")?)?;
    c.setattr("mode", "calendar")?;
    trace!("result=()");
    Ok(())
}

/// Register date transitions.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(date_editor, module)?)?;
    module.add_function(wrap_pyfunction!(calendar_month, module)?)?;
    trace!("result=()");
    Ok(())
}
