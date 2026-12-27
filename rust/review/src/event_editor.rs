//! Event editor transitions and calendar navigation.
use keyboard_workflows::trace;
use pyo3::{prelude::*, types::IntoPyDict};
type Object<'py> = Bound<'py, PyAny>;

/// Reset the event draft after leaving the editor.
/// Parameters: controller - notes controller.
/// Returns: None.
#[pyfunction]
fn reset_event(controller: &Object) -> PyResult<()> {
    trace!("controller=<notes>");
    controller.setattr("_event_value", controller.py().None())?;
    controller.setattr("_event_end_value", controller.py().None())?;
    controller.setattr("_event_editing_end", false)?;
    controller.setattr("_event_field", 0)?;
    controller.setattr("_inline_edit_help_visible", false)?;
    trace!("result=()");
    Ok(())
}

/// Apply one event endpoint to the selected store and restore selection.
/// Parameters: controller - notes controller; entry - selected note; end - true for end time; value - edited timestamp.
/// Returns: None.
fn persist(controller: &Object, entry: &Object, end: bool, value: &Object) -> PyResult<()> {
    trace!("controller=<notes> entry=<private> end={end} value=<timestamp>");
    let store = controller.call_method0("_active_store_for_cursor")?;
    let index = controller.call_method1("_store_index", (controller.getattr("cursor")?,))?;
    let update = if end {
        "update_event_end_at"
    } else {
        "update_event_date_at"
    };
    store.call_method1(update, (index, value))?;
    controller.call_method1("_reload_active_selection", (entry.getattr("id")?,))?;
    trace!("result=()");
    Ok(())
}

/// Focus the opposite endpoint, initializing a missing end one hour after the start.
/// Parameters: controller - notes controller; delta - timedelta constructor.
/// Returns: selected entry when entering end editing, otherwise None.
#[pyfunction]
fn toggle_event_end<'py>(
    controller: &Object<'py>,
    delta: &Object<'py>,
) -> PyResult<Option<Object<'py>>> {
    trace!("controller=<notes> delta=<timedelta>");
    let mut result = None;
    if controller.getattr("_event_editing_end")?.is_truthy()? {
        controller.setattr("_event_editing_end", false)?;
        controller.setattr("_event_field", 0)?;
    } else {
        let entry =
            controller.call_method1("_entry_at_unified_index", (controller.getattr("cursor")?,))?;
        let start = controller.getattr("_event_value")?;
        if !entry.is_none() && !start.is_none() {
            if controller.getattr("_event_end_value")?.is_none() {
                let hour = delta.call((), Some(&[("hours", 1)].into_py_dict(controller.py())?))?;
                let precision =
                    [("second", 0), ("microsecond", 0)].into_py_dict(controller.py())?;
                let value = start.call_method1("__add__", (hour,))?.call_method(
                    "replace",
                    (),
                    Some(&precision),
                )?;
                controller.setattr("_event_end_value", &value)?;
                persist(controller, &entry, true, &value)?;
            }
            controller.setattr("_event_editing_end", true)?;
            controller.setattr("_event_field", 0)?;
            result = Some(entry);
        }
    }
    trace!("result=<private entry present={}>", result.is_some());
    Ok(result)
}

/// Adjust the focused endpoint with the same calendar rules as deadlines.
/// Parameters: controller - notes controller; amount - signed steps.
/// Returns: None.
#[pyfunction]
fn adjust_event(controller: &Object, amount: i64) -> PyResult<()> {
    trace!("controller=<notes> amount={amount}");
    let entry =
        controller.call_method1("_entry_at_unified_index", (controller.getattr("cursor")?,))?;
    if !entry.is_none() {
        let end = controller.getattr("_event_editing_end")?.is_truthy()?;
        let attr = if end {
            "_event_end_value"
        } else {
            "_event_value"
        };
        let current = controller.getattr(attr)?;
        if !current.is_none() {
            let field = controller
                .getattr("_event_fields")?
                .get_item(controller.getattr("_event_field")?)?;
            let value = controller.call_method1("_adjust_datetime", (current, field, amount))?;
            persist(controller, &entry, end, &value)?;
            controller.setattr(attr, value)?;
        }
    }
    trace!("result=()");
    Ok(())
}

/// Roll the calendar year when moving across December or January.
/// Parameters: year - displayed year; month - displayed month; delta - navigation step.
/// Returns: new year and month.
#[pyfunction]
fn calendar_step(year: i64, month: i64, delta: i64) -> (i64, i64) {
    trace!("year={year} month={month} delta={delta}");
    let result = match month + delta {
        m if m < 1 => (year - 1, 12),
        m if m > 12 => (year + 1, 1),
        m => (year, m),
    };
    trace!("result={result:?}");
    result
}

/// Export event editor operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(reset_event, module)?)?;
    module.add_function(wrap_pyfunction!(toggle_event_end, module)?)?;
    module.add_function(wrap_pyfunction!(adjust_event, module)?)?;
    module.add_function(wrap_pyfunction!(calendar_step, module)?)?;
    trace!("result=()");
    Ok(())
}
