//! Map scheduled events and deadlines onto the rolling notes timeline.
use keyboard_workflows::trace;
use pyo3::prelude::*;
type Object<'py> = Bound<'py, PyAny>;
type Span<'py> = (Object<'py>, Option<Object<'py>>, Object<'py>);

/// Map an instant to a bounded position in the visible timeline.
/// Parameters: when - instant to locate; now - clock reference; duration - visible hours; past - whether now is the right edge.
/// Returns: hours from the left edge.
#[pyfunction]
fn timeline_axis(when: &Object, now: &Object, duration: f64, past: bool) -> PyResult<f64> {
    trace!("when=<instant> now=<clock> duration={duration} past={past}");
    let seconds = when
        .call_method1("__sub__", (now,))?
        .call_method0("total_seconds")?
        .extract::<f64>()?;
    let offset = seconds / 3600.0;
    let result = (if past { duration + offset } else { offset })
        .max(0.0)
        .min(duration);
    trace!("result={result}");
    Ok(result)
}

/// Compute local display time and position for a single endpoint.
/// Parameters: instant - timestamp; now - clock reference; duration - visible hours; past - window direction.
/// Returns: position and local clock label.
fn endpoint(instant: &Object, now: &Object, duration: f64, past: bool) -> PyResult<(f64, String)> {
    trace!("instant=<time> now=<clock> duration={duration} past={past}");
    let local = instant.call_method0("astimezone")?;
    let result = (
        timeline_axis(&local, now, duration, past)?,
        local.call_method1("strftime", ("%H:%M",))?.extract()?,
    );
    trace!("result={result:?}");
    Ok(result)
}

/// Place events and deadlines in stable order, preserving event ties before deadlines.
/// Parameters: spans - sorted event spans; deadlines - due entries; now - clock reference; duration - visible hours; past - window direction; item - overlay constructor.
/// Returns: chronological overlay items and event count.
#[pyfunction]
fn timeline_items<'py>(
    mut spans: Vec<Span<'py>>,
    deadlines: &Object<'py>,
    now: &Object<'py>,
    duration: f64,
    past: bool,
    item: &Object<'py>,
) -> PyResult<(Vec<Object<'py>>, usize)> {
    trace!("spans=<private> deadlines=<private> now=<clock> duration={duration} past={past} item=<constructor>");
    let events = spans.len();
    for entry in deadlines.try_iter()? {
        let entry = entry?;
        let due = entry.call_method0("deadline_datetime")?;
        if !due.is_none() {
            spans.push((due, None, entry.getattr("text")?));
        }
    }
    let mut rows = Vec::with_capacity(spans.len());
    for (index, (start, end, text)) in spans.into_iter().enumerate() {
        let kind = if index < events { "event" } else { "deadline" };
        let (position, label) = endpoint(&start, now, duration, past)?;
        let (finish, end_label) = end
            .as_ref()
            .map(|value| endpoint(value, now, duration, past))
            .transpose()?
            .unzip();
        let row = item.call1((kind, position, finish, label, end_label, text))?;
        rows.push((position, row));
    }
    rows.sort_by(|a, b| a.0.total_cmp(&b.0));
    let result = rows.into_iter().map(|(_, row)| row).collect::<Vec<_>>();
    trace!("result=<{} private items> events={events}", result.len());
    Ok((result, events))
}

/// Normalize the timeline selector using the configured fallback.
/// Parameters: requested - requested direction; default - fallback direction.
/// Returns: selected side of the current time.
fn direction<'a>(requested: &'a str, default: &'a str) -> &'a str {
    trace!("requested={requested} default={default}");
    let result = match requested {
        "next" | "past" => requested,
        _ => default,
    };
    trace!("result={result}");
    result
}

/// Grow the current window or restart when the user changes sides.
/// Parameters: current - previous side; hours - existing horizon; requested - selected side; default - fallback side; step - hours per press; limit - maximum hours.
/// Returns: direction and new horizon.
#[pyfunction]
fn cycle_timeline(
    current: &str,
    hours: i64,
    requested: &str,
    default: &str,
    step: i64,
    limit: i64,
) -> (String, i64) {
    trace!("current={current} hours={hours} requested={requested} default={default} step={step} limit={limit}");
    let side = direction(requested, default);
    let result = (
        side.to_owned(),
        if current == side {
            hours.saturating_add(step).min(limit)
        } else {
            step
        },
    );
    trace!("result={result:?}");
    result
}

/// Register timeline operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(timeline_axis, module)?)?;
    module.add_function(wrap_pyfunction!(timeline_items, module)?)?;
    module.add_function(wrap_pyfunction!(cycle_timeline, module)?)?;
    trace!("result=()");
    Ok(())
}
