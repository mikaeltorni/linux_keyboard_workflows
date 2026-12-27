//! Numeric fields shared by the notes popup and inline editor.
use keyboard_workflows::trace;
use pyo3::{exceptions::PyValueError, prelude::*};

/// Compute the Gregorian month length.
/// Parameters: year - calendar year; month - one-based calendar month.
/// Returns: last valid day.
fn last_day(year: i64, month: i64) -> i64 {
    trace!("year={year} month={month}");
    let result = match month {
        2 if year % 400 == 0 || year % 4 == 0 && year % 100 != 0 => 29,
        2 => 28,
        4 | 6 | 9 | 11 => 30,
        _ => 31,
    };
    trace!("result={result}");
    result
}

/// Wrap a single clock or calendar field without carrying into adjacent units.
/// Parameters: date - year, month, day, hour and minute; field - focused unit; amount - signed steps.
/// Returns: adjusted date components with the day clamped to its month.
#[pyfunction]
fn step_date(
    date: (i64, i64, i64, i64, i64),
    field: &str,
    amount: i64,
) -> PyResult<(i64, i64, i64, i64, i64)> {
    trace!("date={date:?} field={field} amount={amount}");
    let (mut y, mut m, mut d, mut h, mut min) = date;
    match field {
        "hour" => h = (h + amount.rem_euclid(24)) % 24,
        "minute" => min = (min + amount.rem_euclid(60)) % 60,
        "day" => {
            let end = last_day(y, m);
            d = (d - 1 + amount.rem_euclid(end)) % end + 1;
        }
        "month" => m = (m - 1 + amount.rem_euclid(12)) % 12 + 1,
        "year" => y = y.saturating_add(amount).clamp(1, 9999),
        _ => {
            return Err(PyValueError::new_err(format!(
                "unknown deadline field: {field}"
            )))
        }
    }
    let result = (y, m, d.min(last_day(y, m)), h, min);
    trace!("result={result:?}");
    Ok(result)
}

/// Resolve the editable duration unit.
/// Parameters: field - selected name.
/// Returns: index in hours, minutes, seconds order.
fn duration_index(field: &str) -> PyResult<usize> {
    trace!("field={field}");
    let result = match field {
        "hour" => 0,
        "minute" => 1,
        "second" => 2,
        _ => {
            return Err(PyValueError::new_err(format!(
                "unknown notify-before field: {field}"
            )))
        }
    };
    trace!("result={result}");
    Ok(result)
}

/// Split a duration without reducing hours to time of day.
/// Parameters: total - signed whole seconds.
/// Returns: hours, minutes and seconds.
fn parts(total: i64) -> [i64; 3] {
    trace!("total={total}");
    let result = [
        total.div_euclid(3600),
        total.rem_euclid(3600) / 60,
        total.rem_euclid(60),
    ];
    trace!("result={result:?}");
    result
}

/// Step or replace a duration component, snapping reminders in the direction of travel.
/// Parameters: total - seconds; field - unit; amount - steps or typed number; step - minute interval; replace - use literal input.
/// Returns: adjusted whole seconds.
#[pyfunction]
fn edit_duration(total: i64, field: &str, amount: i64, step: i64, replace: bool) -> PyResult<i64> {
    trace!("total={total} field={field} amount={amount} step={step} replace={replace}");
    let i = duration_index(field)?;
    let mut values = parts(total);
    let old = values[i];
    values[i] = if replace {
        amount
    } else if i == 0 {
        (old + amount).max(0)
    } else if i == 1 && amount != 0 && step > 1 {
        let grid = if amount > 0 {
            old / step
        } else {
            (old + step - 1) / step
        };
        ((grid + amount) * step).rem_euclid(60)
    } else {
        (old + amount).rem_euclid(60)
    };
    let result = values[0] * 3600 + values[1] * 60 + values[2];
    trace!("result={result}");
    Ok(result)
}

/// Pad the three duration fields for display.
/// Parameters: total - signed whole seconds.
/// Returns: hour, minute and second strings.
#[pyfunction]
fn duration_labels(total: i64) -> (String, String, String) {
    trace!("total={total}");
    let [h, m, s] = parts(total);
    let result = (format!("{h:02}"), format!("{m:02}"), format!("{s:02}"));
    trace!("result={result:?}");
    result
}

/// Validate a typed value against its unit's range.
/// Parameters: field - unit; calendar - calendar versus elapsed time; value - typed integer.
/// Returns: whether the unit allows that number.
fn allowed(field: &str, calendar: bool, value: i64) -> bool {
    trace!("field={field} calendar={calendar} value={value}");
    let result = match field {
        "hour" if calendar => (0..24).contains(&value),
        "hour" => (0..100).contains(&value),
        "day" => (1..=31).contains(&value),
        "month" => (1..=12).contains(&value),
        "year" => (1..=9999).contains(&value),
        _ => (0..60).contains(&value),
    };
    trace!("result={result}");
    result
}

/// Consume one digit and retain a restart digit on an invalid full field.
/// Parameters: prefix - pending digits; digit - new number; field - selected unit; calendar - date mode; month - optional year and month.
/// Returns: next buffer and optional accepted value.
#[pyfunction]
fn time_digit(
    prefix: &str,
    digit: u8,
    field: &str,
    calendar: bool,
    month: Option<(i64, i64)>,
) -> PyResult<(String, Option<i64>)> {
    trace!("prefix={prefix} digit={digit} field={field} calendar={calendar} month={month:?}");
    let width = if field == "year" { 4 } else { 2 };
    let mut buffer = if prefix.len() >= width {
        digit.to_string()
    } else {
        format!("{prefix}{digit}")
    };
    let value = buffer
        .parse::<i64>()
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    let accepted = if !allowed(field, calendar, value) {
        if buffer.len() == width {
            buffer = digit.to_string();
        }
        None
    } else if field == "day" && month.is_some_and(|(y, m)| value > last_day(y, m)) {
        None
    } else {
        if buffer.len() >= width && (!calendar || month.is_some()) {
            buffer.clear();
        }
        Some(value)
    };
    trace!("result=({buffer},{accepted:?})");
    Ok((buffer, accepted))
}

/// Export notes field operations.
/// Parameters: module - Python extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=<keyboard_review>");
    module.add_function(wrap_pyfunction!(step_date, module)?)?;
    module.add_function(wrap_pyfunction!(time_digit, module)?)?;
    module.add_function(wrap_pyfunction!(edit_duration, module)?)?;
    module.add_function(wrap_pyfunction!(duration_labels, module)?)?;
    trace!("result=()");
    Ok(())
}
