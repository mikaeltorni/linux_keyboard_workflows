//! Recurrence selections and editable date bounds.
use keyboard_workflows::{notes::recurrence, trace};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyDict};
type Object<'py> = Bound<'py, PyAny>;

/// Convert the editor's weekly choices to a stored rule.
/// Parameters: days - selected weekdays; toggle - optional weekday to switch.
/// Returns: replacement rule or None.
#[pyfunction]
fn weekly_rule(days: Vec<usize>, toggle: Option<usize>) -> PyResult<Option<String>> {
    trace!("days={days:?} toggle={toggle:?}");
    let result = recurrence::weekly_selection(days, toggle).map_err(PyValueError::new_err)?;
    trace!("result={result:?}");
    Ok(result)
}

/// Select monthly or annual repetition using local calendar components.
/// Parameters: kind - frequency key; month - local month; day - local day; previous - current rule.
/// Returns: replacement rule or None.
#[pyfunction]
fn frequency_rule(
    kind: &str,
    month: i64,
    day: i64,
    previous: Option<&str>,
) -> PyResult<Option<String>> {
    trace!("kind={kind} month={month} day={day} previous={previous:?}");
    let result = recurrence::date_selection(kind == "monthly", month, day, previous)
        .map_err(PyValueError::new_err)?;
    trace!("result={result:?}");
    Ok(result)
}

/// Prepare the editable date bounds without modifying the entry.
/// Parameters: entry - selected note; clock - local date/time provider.
/// Returns: popup draft carrying existing bounds and an initial day.
#[pyfunction]
fn recurrence_draft<'py>(entry: &Object<'py>, clock: &Object<'py>) -> PyResult<Bound<'py, PyDict>> {
    trace!("entry=<private> clock=<datetime>");
    let draft = PyDict::new(entry.py());
    let moment = entry.call_method0("event_date_datetime")?;
    let seed = if moment.is_none() {
        clock.call_method0("now")?.call_method0("astimezone")?
    } else {
        moment
    };
    draft.set_item("note_id", entry.getattr("id")?)?;
    draft.set_item("start", entry.call_method0("recurrence_start_date")?)?;
    draft.set_item("end", entry.call_method0("recurrence_end_date")?)?;
    draft.set_item("seed", seed.call_method0("date")?)?;
    draft.set_item("editing_end", false)?;
    draft.set_item("field", 0)?;
    draft.set_item("error", entry.py().None())?;
    trace!("result=<private draft>");
    Ok(draft)
}

/// Seed an empty date or apply the shared deadline editor's calendar rules.
/// Parameters: controller - notes controller; draft - editable bounds; clock - datetime constructor; amount - signed steps.
/// Returns: None.
#[pyfunction]
fn adjust_bound(controller: &Object, draft: &Object, clock: &Object, amount: i64) -> PyResult<()> {
    trace!("controller=<notes> draft=<private> clock=<datetime> amount={amount}");
    let key = if draft.call_method1("get", ("editing_end",))?.is_truthy()? {
        "end"
    } else {
        "start"
    };
    let current = draft.call_method1("get", (key,))?;
    let value = if current.is_none() {
        draft.get_item("seed")?
    } else {
        let index = draft.call_method1("get", ("field", 0))?;
        let field = controller
            .getattr("_recurrence_window_fields")?
            .get_item(index)?;
        let moment = clock.call1((
            current.getattr("year")?,
            current.getattr("month")?,
            current.getattr("day")?,
        ))?;
        controller
            .call_method1("_adjust_datetime", (moment, field, amount))?
            .call_method0("date")?
    };
    draft.set_item(key, value)?;
    draft.set_item("error", draft.py().None())?;
    trace!("result=()");
    Ok(())
}

/// Render one optional bound and bracket its focused calendar unit.
/// Parameters: value - optional day; label - bound caption; focused - active bound; index - selected unit.
/// Returns: labelled date or open marker.
fn bound(value: &Object, label: &str, focused: bool, index: usize) -> PyResult<String> {
    trace!("value=<date> label={label} focused={focused} index={index}");
    let marker = if focused { "▸" } else { " " };
    let shown = if value.is_none() {
        "—".to_string()
    } else {
        let mut pieces = Vec::new();
        for (i, pattern) in ["%d", "%m", "%Y"].iter().enumerate() {
            let part = value
                .call_method1("strftime", (*pattern,))?
                .extract::<String>()?;
            pieces.push(if focused && i == index {
                format!("[{part}]")
            } else {
                part
            });
        }
        pieces.join(".")
    };
    let result = format!("{marker}{label} {shown}");
    trace!("result={result}");
    Ok(result)
}

/// Compose the repeat window with a Unicode-safe note preview.
/// Parameters: draft - current bounds; text - note body; rule - recurrence label; hints - keyboard help.
/// Returns: popup text.
#[pyfunction]
fn recurrence_body(draft: &Object, text: &str, rule: &str, hints: &str) -> PyResult<String> {
    trace!("draft=<private> text=<private> rule={rule} hints={hints}");
    let preview = if text.chars().count() > 40 {
        format!("{}…", text.chars().take(37).collect::<String>())
    } else {
        text.to_string()
    };
    let mut result = format!("🔁 repeat window — «{preview}»");
    if !rule.is_empty() {
        result.push(' ');
        result.push_str(rule);
    }
    let end = draft
        .call_method1("get", ("editing_end", false))?
        .is_truthy()?;
    let index = draft.call_method1("get", ("field", 0))?.extract()?;
    let left = bound(&draft.call_method1("get", ("start",))?, "from", !end, index)?;
    let right = bound(&draft.call_method1("get", ("end",))?, "until", end, index)?;
    result.push_str(&format!("\n{left}   {right}"));
    let error = draft.call_method1("get", ("error",))?;
    if error.is_truthy()? {
        result.push_str(&format!("\n⚠ {error}"));
    }
    result.push('\n');
    result.push_str(hints);
    trace!("result=<private popup>");
    Ok(result)
}

/// Export recurrence editing operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(weekly_rule, module)?)?;
    module.add_function(wrap_pyfunction!(frequency_rule, module)?)?;
    module.add_function(wrap_pyfunction!(recurrence_draft, module)?)?;
    module.add_function(wrap_pyfunction!(adjust_bound, module)?)?;
    module.add_function(wrap_pyfunction!(recurrence_body, module)?)?;
    trace!("result=()");
    Ok(())
}
