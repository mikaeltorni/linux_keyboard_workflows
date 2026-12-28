//! Interpret published account windows and rank accounts for scheduled work.
use super::Obj;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{PyBool, PyDict, PyFloat, PyInt, PyList},
};

#[derive(Default)]
struct Limits<'p> {
    short: Option<Obj<'p>>,
    week: Option<Obj<'p>>,
    day: Option<Obj<'p>>,
}

/// Read the first window for each recognized label.
/// Parameters: rows - published windows in source order.
/// Returns: first short, weekly and daily records.
fn limits<'p>(rows: &[Obj<'p>]) -> PyResult<Limits<'p>> {
    trace!("rows=<usage>");
    let mut result = Limits::default();
    for row in rows {
        let label = row.call_method1("get", ("label",))?.str()?.to_string();
        let slot = match label.trim().to_lowercase().as_str() {
            "5h" | "5hr" | "5-hour" => &mut result.short,
            "week" | "weekly" | "7d" => &mut result.week,
            "24h" | "day" | "daily" => &mut result.day,
            _ => continue,
        };
        slot.get_or_insert_with(|| row.clone());
    }
    trace!("result=<limits>");
    Ok(result)
}

/// Filter snapshot records while preserving their order.
/// Parameters: source - optional sequence of records.
/// Returns: dictionaries only.
fn records<'p>(source: &Obj<'p>) -> PyResult<Vec<Obj<'p>>> {
    trace!("source=<status>");
    let mut result = Vec::new();
    if source.is_truthy()? {
        for item in source.try_iter()? {
            let row = item?;
            if row.is_instance_of::<PyDict>() {
                result.push(row)
            }
        }
    }
    trace!("result=<rows>");
    Ok(result)
}

/// Accept numeric status fields without treating booleans as numbers.
/// Parameters: row - optional usage record; name - field to read.
/// Returns: original numeric object when present.
fn numeric<'p>(row: Option<&Obj<'p>>, name: &str) -> PyResult<Option<Obj<'p>>> {
    trace!("row=<window> name={name}");
    let value = row
        .map(|row| row.call_method1("get", (name,)))
        .transpose()?;
    let result = value.filter(|n| {
        !n.is_instance_of::<PyBool>()
            && (n.is_instance_of::<PyFloat>() || n.is_instance_of::<PyInt>())
    });
    trace!("result=<number>");
    Ok(result)
}

/// Read the usage of one recognized window.
/// Parameters: row - optional window.
/// Returns: percentage when available.
fn used(row: Option<&Obj>) -> PyResult<Option<f64>> {
    trace!("row=<window>");
    let result = numeric(row, "used_percent")?
        .map(|n| n.extract::<f64>())
        .transpose()?;
    trace!("result=<usage>");
    Ok(result)
}

/// Calculate remaining capacity, including the weekly funding ceiling.
/// Parameters: short - five-hour usage; long - weekly or daily usage.
/// Returns: usable short capacity and remaining long capacity, or no reading.
fn capacity(short: Option<f64>, long: Option<f64>) -> Option<(f64, f64)> {
    trace!("short=<usage> long=<usage>");
    let remaining = |v: Option<f64>| (100.0 - v.unwrap_or_default()).min(100.0).max(0.0);
    let result = if short.is_none() && long.is_none() {
        None
    } else {
        let budget = remaining(long);
        // A full five-hour window consumes one fifth of the longer allowance.
        Some((remaining(short).min(budget / 0.20), budget))
    };
    trace!("result=<capacity>");
    result
}

/// Select usage readings, preferring the weekly limit to a daily fallback.
/// Parameters: windows - account usage records.
/// Returns: short and long usage percentages.
fn readings(windows: &Obj) -> PyResult<(Option<f64>, Option<f64>)> {
    trace!("windows=<status>");
    let parsed = limits(&records(windows)?)?;
    let result = (
        used(parsed.short.as_ref())?,
        used(parsed.week.or(parsed.day).as_ref())?,
    );
    trace!("result=<usage>");
    Ok(result)
}

/// Compute the ranking key for a single account.
/// Parameters: windows - account usage records.
/// Returns: available short and long percentages.
#[pyfunction]
fn account_availability(windows: &Obj) -> PyResult<Option<(f64, f64)>> {
    trace!("windows=<status>");
    let (short, long) = readings(windows)?;
    let result = capacity(short, long);
    trace!("result=<capacity>");
    Ok(result)
}

/// Validate registry identifiers without truncating Python integers.
/// Parameters: value - candidate account identifier.
/// Returns: positive non-boolean identifier when valid.
#[pyfunction]
fn account_id<'p>(value: &Obj<'p>) -> PyResult<Option<Obj<'p>>> {
    trace!("value=<account>");
    let valid =
        value.is_instance_of::<PyInt>() && !value.is_instance_of::<PyBool>() && value.gt(0)?;
    let result = valid.then(|| value.clone());
    trace!("result=<account>");
    Ok(result)
}

/// Rank eligible accounts, tracking complete resets and the lowest registry id.
/// Parameters: instances - account status array.
/// Returns: best available id, whether every account is reset, and fallback id.
#[pyfunction]
fn account_fleet<'p>(instances: &Obj<'p>) -> PyResult<(Option<Obj<'p>>, bool, Option<Obj<'p>>)> {
    trace!("instances=<accounts>");
    let mut best: Option<Obj> = None;
    let mut lowest: Option<Obj> = None;
    let mut score = None;
    let mut reset = true;
    if instances.is_instance_of::<PyList>() {
        for row in records(instances)? {
            let Some(id) = account_id(&row.call_method1("get", ("id",))?)? else {
                continue;
            };
            if match &lowest {
                None => true,
                Some(old) => id.lt(old)?,
            } {
                lowest = Some(id.clone())
            }
            let windows = row.call_method1("get", ("windows",))?;
            let (short, long) = if windows.is_instance_of::<PyList>() {
                readings(&windows)?
            } else {
                (None, None)
            };
            reset &= short.is_some_and(|v| v <= 0.0) && long.is_some_and(|v| v <= 0.0);
            if let Some(key) = capacity(short, long) {
                if match &best {
                    None => true,
                    Some(old) => Some(key) > score || (Some(key) == score && id.gt(old)?),
                } {
                    score = Some(key);
                    best = Some(id);
                }
            }
        }
    }
    trace!("result=<fleet>");
    Ok((best, reset && lowest.is_some(), lowest))
}

/// Locate a matching account while distinguishing missing and empty records.
/// Parameters: cli - status snapshot; id - requested identifier.
/// Returns: published list, empty list for missing usage, or None for a missing account.
#[pyfunction]
fn account_windows<'p>(cli: &Obj<'p>, id: &Obj) -> PyResult<Option<Obj<'p>>> {
    trace!("cli=<status> id=<account>");
    let instances = cli.call_method1("get", ("instances",))?;
    let mut result = None;
    if instances.is_instance_of::<PyList>() {
        for row in records(&instances)? {
            let raw = row.call_method1("get", ("id",))?;
            if raw.is_instance_of::<PyInt>() && !raw.is_instance_of::<PyBool>() && raw.eq(id)? {
                let windows = row.call_method1("get", ("windows",))?;
                result = Some(if windows.is_instance_of::<PyList>() {
                    windows
                } else {
                    PyList::empty(cli.py()).into_any()
                });
                break;
            }
        }
    }
    trace!("result=<windows>");
    Ok(result)
}

/// Resolve a strictly future reset using the caller's timezone-aware clock.
/// Parameters: row - optional usage window; now - reference instant; exhausted - require depletion.
/// Returns: future UTC datetime when eligible.
fn future<'p>(row: Option<&Obj<'p>>, now: &Obj, exhausted: bool) -> PyResult<Option<Obj<'p>>> {
    trace!("row=<window> now=<clock> exhausted={exhausted}");
    let mut result = None;
    if !exhausted || used(row)?.is_some_and(|v| v >= 100.0) {
        if let Some(epoch) = numeric(row, "resets_at")? {
            let datetime = epoch.py().import("datetime")?;
            let when = datetime.getattr("datetime")?.call_method1(
                "fromtimestamp",
                (epoch, datetime.getattr("timezone")?.getattr("utc")?),
            )?;
            if when.gt(now)? {
                result = Some(when)
            }
        }
    }
    trace!("result=<reset>");
    Ok(result)
}

/// Resolve the blocking Codex limit or the nearest future reset for any CLI.
/// Parameters: windows - usage records; now - reference datetime; codex - prioritize exhausted limits.
/// Returns: optional reset instant and the scheduling reason.
#[pyfunction]
fn account_reset<'p>(
    windows: &Obj<'p>,
    now: &Obj,
    codex: bool,
) -> PyResult<(Option<Obj<'p>>, &'static str)> {
    trace!("windows=<status> now=<clock> codex={codex}");
    let rows = records(windows)?;
    if codex {
        let parsed = limits(&rows)?;
        let reason = if parsed.week.is_some() {
            "week_exhausted"
        } else {
            "24h_exhausted"
        };
        let long = future(parsed.week.or(parsed.day).as_ref(), now, true)?;
        let short = future(parsed.short.as_ref(), now, true)?;
        let blocking = match (long, short) {
            (Some(a), Some(b)) => Some((if b.gt(&a)? { b } else { a }, "both_exhausted")),
            (Some(a), None) => Some((a, reason)),
            (None, Some(b)) => Some((b, "5h_exhausted")),
            _ => None,
        };
        if let Some((when, reason)) = blocking {
            trace!("result=<reset> {reason}");
            return Ok((Some(when), reason));
        }
    }
    let mut first: Option<Obj> = None;
    for row in &rows {
        if let Some(when) = future(Some(row), now, false)? {
            if match &first {
                None => true,
                Some(old) => when.lt(old)?,
            } {
                first = Some(when)
            }
        }
    }
    let reason = if first.is_some() { "soonest" } else { "none" };
    trace!("result=<reset> {reason}");
    Ok((first, reason))
}

/// Bind scheduling operations to the review extension.
/// Parameters: module - Python extension.
/// Returns: None.
pub(super) fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<review>");
    module.add_function(wrap_pyfunction!(account_reset, module)?)?;
    module.add_function(wrap_pyfunction!(account_windows, module)?)?;
    module.add_function(wrap_pyfunction!(account_fleet, module)?)?;
    module.add_function(wrap_pyfunction!(account_id, module)?)?;
    module.add_function(wrap_pyfunction!(account_availability, module)?)?;
    trace!("result=None");
    Ok(())
}
