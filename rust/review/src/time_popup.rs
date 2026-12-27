//! Date editor display, including partial keyboard input.
use keyboard_workflows::trace;
use pyo3::{exceptions::PyKeyError, prelude::*};

type Object<'py> = Bound<'py, PyAny>;

/// Replace the active part with any digits still being entered.
/// Parameters: parts - bracketed fields; field - active position; digits - partial number.
/// Returns: None.
fn typed(parts: &Object, field: Option<usize>, digits: &str) -> PyResult<()> {
    trace!("parts={parts} field={field:?} digits={digits}");
    if let Some(index) = field.filter(|_| !digits.is_empty()) {
        parts.set_item(index, format!("[{digits}]"))?;
    }
    trace!("result=()");
    Ok(())
}

/// Render one local timestamp with the locale's short weekday.
/// Parameters: controller - notes controller; value - timestamp; field - active part; digits - partial input.
/// Returns: weekday, time and date.
fn stamp(
    controller: &Object,
    value: &Object,
    field: Option<usize>,
    digits: &str,
) -> PyResult<String> {
    trace!("controller=<notes> value={value} field={field:?} digits={digits}");
    let local = value.call_method0("astimezone")?;
    let parts = controller.call_method1("_bracketed_time_fields", (&local, field))?;
    typed(&parts, field, digits)?;
    let [h, m, d, mo, y]: [String; 5] = parts.extract()?;
    let weekday = local.call_method1("strftime", ("%a",))?;
    let result = format!("{weekday} {h}:{m} {d}.{mo}.{y}");
    trace!("result={result}");
    Ok(result)
}

/// Mark the edited endpoint and display an open end explicitly.
/// Parameters: controller - notes controller; end - focus end time; field - active part; digits - partial input; repeat - recurrence label.
/// Returns: event rows in display order.
fn event(
    controller: &Object,
    end: bool,
    field: usize,
    digits: &str,
    repeat: &str,
) -> PyResult<Vec<String>> {
    trace!("controller=<notes> end={end} field={field} digits={digits} repeat={repeat}");
    let mut rows = Vec::new();
    for (is_end, label, attr) in [
        (false, "start", "_event_value"),
        (true, "end", "_event_end_value"),
    ] {
        let focused = end == is_end;
        let marker = if focused { "▶ " } else { "  " };
        let value = controller.getattr(attr)?;
        if !value.is_none() {
            let time = stamp(controller, &value, focused.then_some(field), digits)?;
            rows.push(format!("{marker}{label} {time}"));
        } else if is_end {
            rows.push(format!("{marker}end —"));
        }
    }
    rows.push(format!("repeat: {repeat}"));
    trace!("result={rows:?}");
    Ok(rows)
}

/// Render the selected schedule or notification duration.
/// Parameters: controller - notes controller; attr - duration attribute; field - active part; digits - partial input; zero - empty duration.
/// Returns: marked duration row.
fn duration_row(
    controller: &Object,
    attr: &str,
    field: usize,
    digits: &str,
    zero: &Object,
) -> PyResult<String> {
    trace!("controller=<notes> attr={attr} field={field} digits={digits} zero={zero}");
    let value = controller.getattr(attr)?;
    let duration = if value.is_truthy()? { &value } else { zero };
    let parts = controller.call_method1("_bracketed_duration_fields", (duration, field))?;
    typed(&parts, Some(field), digits)?;
    let fields: Vec<String> = parts.extract()?;
    let result = format!("▶ {}", fields.join(":"));
    trace!("result={result}");
    Ok(result)
}

/// Compose popup fields and the two mode-specific keyboard hints.
/// Parameters: controller - notes controller; kind - editor name; preview - note text; field - active part; digits - partial input; end - focus end time; repeat - recurrence label; step - notification increment; zero - empty duration.
/// Returns: rows, adjustment hint and deletion hint.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn time_popup(
    controller: &Object,
    kind: &str,
    preview: &str,
    field: usize,
    digits: &str,
    end: bool,
    repeat: &str,
    step: i64,
    zero: &Object,
) -> PyResult<(Vec<String>, String, String)> {
    trace!("controller=<notes> kind={kind} preview=<private> field={field} digits={digits} end={end} repeat={repeat} step={step} zero={zero}");
    let preview = if preview.chars().count() > 44 {
        format!("{}…", preview.chars().take(41).collect::<String>())
    } else {
        preview.to_owned()
    };
    let controls = "←/→ field  ↑/↓ adjust";
    let (title, mut rows, suffix, clear) = match kind {
        "event" => (
            "📅 event date",
            event(controller, end, field, digits, repeat)?,
            "  tab or e start/end  1-7 weekly  m/y monthly/yearly".to_owned(),
            "end/event",
        ),
        "deadline" => {
            let value = controller.getattr("_deadline_value")?;
            let time = if value.is_none() {
                "no deadline".to_owned()
            } else {
                stamp(controller, &value, Some(field), digits)?
            };
            (
                "⏰ deadline",
                vec![format!("▶ {time}")],
                String::new(),
                "deadline",
            )
        }
        "notify_before" | "schedule" => {
            let (title, suffix, clear, attr) = if kind == "schedule" {
                (
                    "⏳ schedule",
                    " duration".to_owned(),
                    "schedule",
                    "_schedule_value",
                )
            } else {
                (
                    "🔔 notify before",
                    format!(" ({step}-min steps)"),
                    "notify-before",
                    "_notify_before_value",
                )
            };
            let row = duration_row(controller, attr, field, digits, zero)?;
            (title, vec![row], suffix, clear)
        }
        _ => return Err(PyKeyError::new_err(kind.to_string())),
    };
    rows.insert(0, format!("{title} — «{preview}»"));
    let result = (
        rows,
        format!("{controls}{suffix}"),
        format!("del clear {clear}"),
    );
    trace!("result=(<private popup>,{},{})", result.1, result.2);
    Ok(result)
}

/// Export the date editor display.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(time_popup, module)?)?;
    trace!("result=()");
    Ok(())
}
