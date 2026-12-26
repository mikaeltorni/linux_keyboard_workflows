//! Project completion calculations shared by store and notification views.
mod float;
mod integer;

use super::Outcome;
use crate::trace;
use integer::Integer;
use serde::Deserialize;
use serde_json::{json, Number, Value};
use std::str::FromStr;

/// Optional property selection keeps remaining independent of percent overflow.
#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
enum Field {
    Remaining,
    Percent,
}

#[derive(Deserialize)]
struct Request {
    done: Number,
    total: Number,
    field: Option<Field>,
}

/// Convert an arbitrary-precision integer to a JSON number.
/// Parameters: value - integer to transport.
/// Returns: an arbitrary-precision JSON number or a serialization error.
fn number(value: &Integer) -> Result<Number, String> {
    Number::from_str(&value.as_string()).map_err(|error| error.to_string())
}

/// Calculate nonnegative remaining work.
/// Parameters: done - arbitrary-precision done count; total - arbitrary-precision total.
/// Returns: max(total-done, 0) as a JSON number.
fn remaining(done: &Integer, total: &Integer) -> Result<Number, String> {
    number(&total.sub(done).max_zero())
}

/// Calculate Python-compatible rounded completion percentage.
/// Parameters: done - arbitrary-precision done count; total - arbitrary-precision total.
/// Returns: the rounded percentage as a JSON number or Python's overflow error.
fn percent(done: &Integer, total: &Integer) -> Result<Number, String> {
    number(&float::percent(done, total)?)
}

/// Calculate remaining count and Python-compatible rounded percentage.
/// Parameters: arguments - arbitrary-precision done/total and optional field selector.
/// Returns: the selected value, or both values when no selector is supplied.
pub fn calculate(arguments: Value) -> Outcome<Value> {
    trace!("completion::calculate: arguments=<counts>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let done = Integer::parse(&request.done.to_string())?;
    let total = Integer::parse(&request.total.to_string())?;
    let result = match request.field {
        Some(Field::Remaining) => json!({"remaining": remaining(&done, &total)?}),
        Some(Field::Percent) => json!({"percent": percent(&done, &total)?}),
        None => json!({
            "remaining": remaining(&done, &total)?,
            "percent": percent(&done, &total)?,
        }),
    };
    trace!("completion::calculate: result=<counts>");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Check zero, ordinary, half-even, over-complete, negative, and huge counts.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn matches_python_rounding_and_remaining() {
        trace!("matches_python_rounding_and_remaining: parameters=none");
        for (done, total, remaining, percent) in [
            (0, 0, 0, 0),
            (1, 3, 2, 33),
            (2, 3, 1, 67),
            (1, 8, 7, 12),
            (3, 8, 5, 38),
            (2, 1, 0, 200),
            (-1, 3, 4, -33),
            (1, -3, 0, -33),
            (-1, -3, 0, 33),
        ] {
            let result = calculate(json!({"done": done, "total": total})).unwrap();
            assert_eq!(result["remaining"], json!(remaining));
            assert_eq!(result["percent"], json!(percent));
        }
        trace!("matches_python_rounding_and_remaining: result=ok");
    }

    /// Check arbitrary-precision transport and the reported double-rounding case.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn preserves_arbitrary_precision_and_operation_order() {
        for (done, total, expected_remaining, expected_percent) in [
            (
                "46116860184268890",
                "9223372036853777900",
                "9177255176669509010",
                "0",
            ),
            ("9223372036854775808", "1", "0", "922337203685477580800"),
            (
                "10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
                "10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
                "0",
                "100",
            ),
        ] {
            let result = calculate(json!({
                "done": Number::from_str(done).unwrap(),
                "total": Number::from_str(total).unwrap(),
            }))
            .unwrap();
            assert_eq!(result["remaining"], Value::Number(Number::from_str(expected_remaining).unwrap()));
            assert_eq!(result["percent"], Value::Number(Number::from_str(expected_percent).unwrap()));
        }
    }

    /// Check that remaining does not depend on percentage overflow.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn selects_properties_independently() {
        let done = Number::from_str(&"1".repeat(401)).unwrap();
        let remaining = calculate(json!({"done": done, "total": 1, "field": "remaining"}));
        assert_eq!(remaining.unwrap()["remaining"], json!(0));
        let percent = calculate(json!({"done": done, "total": 1, "field": "percent"}));
        assert_eq!(percent.unwrap_err(), float::OVERFLOW);
        assert!(calculate(json!({"done": 1.5, "total": 1})).is_err());
    }
}
