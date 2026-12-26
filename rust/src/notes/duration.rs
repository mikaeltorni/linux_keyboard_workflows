//! Notification and schedule durations shared by note editing and reading.
use super::Outcome;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};

const MICROSECONDS: i128 = 1_000_000;
const SECONDS_PER_DAY: i128 = 86_400;
const MAXIMUM: i128 = (999_999_999 * SECONDS_PER_DAY + 86_399) * MICROSECONDS + 999_999;

#[derive(Deserialize)]
#[serde(untagged)]
enum Input {
    Text(String),
    Delta {
        days: i64,
        seconds: i64,
        microseconds: i64,
    },
}

#[derive(Deserialize)]
struct Request {
    value: Input,
}

/// Parse the stored HH:MM:SS representation without wrapping long hours.
/// Parameters: value - duration text.
/// Returns: nonnegative total microseconds or the first format error.
fn parse(value: &str) -> Outcome<i128> {
    trace!("duration::parse: value={value:?}");
    let parts: Vec<_> = value.split(':').collect();
    if parts.len() != 3
        || parts
            .iter()
            .any(|part| part.is_empty() || !part.bytes().all(|byte| byte.is_ascii_digit()))
    {
        return Err("notify_before must be HH:MM:SS".into());
    }
    let numbers = parts
        .iter()
        .map(|part| {
            part.parse::<i128>()
                .map_err(|_| "notify_before must be HH:MM:SS".to_owned())
        })
        .collect::<Outcome<Vec<_>>>()?;
    if !(0..60).contains(&numbers[1]) || !(0..60).contains(&numbers[2]) {
        return Err("notify_before minutes and seconds must be 0-59".into());
    }
    let seconds = numbers[0]
        .checked_mul(3600)
        .and_then(|hours| hours.checked_add(numbers[1] * 60 + numbers[2]))
        .ok_or("notify_before is out of range")?;
    let result = seconds
        .checked_mul(MICROSECONDS)
        .ok_or("notify_before is out of range")?;
    trace!("duration::parse: result={result}");
    Ok(result)
}

/// Format a nonnegative duration using Python's truncated whole seconds.
/// Parameters: microseconds - nonnegative total duration.
/// Returns: canonical HH:MM:SS text with unwrapped hours.
fn canonical(microseconds: i128) -> String {
    trace!("duration::canonical: microseconds={microseconds}");
    let seconds = microseconds / MICROSECONDS;
    let hours = seconds / 3600;
    let minutes = seconds / 60 % 60;
    let seconds = seconds % 60;
    let result = format!("{hours:02}:{minutes:02}:{seconds:02}");
    trace!("duration::canonical: result={result}");
    result
}

/// Parse or normalize one string or Python timedelta representation.
/// Parameters: arguments - object containing text or timedelta day fields.
/// Returns: total microseconds and canonical duration text.
pub fn describe(arguments: Value) -> Outcome<Value> {
    trace!("duration::describe: arguments=<duration>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let microseconds = match request.value {
        Input::Text(value) => parse(&value)?,
        Input::Delta {
            days,
            seconds,
            microseconds,
        } => {
            (i128::from(days) * SECONDS_PER_DAY + i128::from(seconds)) * MICROSECONDS
                + i128::from(microseconds)
        }
    };
    if microseconds < 0 {
        return Err("notify_before must not be negative".into());
    }
    if microseconds > MAXIMUM {
        return Err("notify_before is out of range".into());
    }
    let result = json!({
        "microseconds": microseconds,
        "canonical": canonical(microseconds),
    });
    trace!("duration::describe: result={result}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Verify text parsing and unwrapped canonical hours.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn parses_and_formats_text() {
        trace!("parses_and_formats_text: parameters=none");
        let result = describe(json!({"value": "100:02:03"})).unwrap();
        assert_eq!(result["microseconds"], json!(360_123_000_000_i128));
        assert_eq!(result["canonical"], "100:02:03");
        for value in ["1:2", "00:60:00", "00:00:60", "-01:00:00"] {
            assert!(
                describe(json!({"value": value})).is_err(),
                "accepted {value}"
            );
        }
        trace!("parses_and_formats_text: result=ok");
    }

    /// Verify timedelta fields, fraction truncation, and negative rejection.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn normalizes_timedelta_fields() {
        trace!("normalizes_timedelta_fields: parameters=none");
        let result = describe(json!({"value": {
            "days": 2, "seconds": 11_045, "microseconds": 999_999
        }}))
        .unwrap();
        assert_eq!(result["canonical"], "51:04:05");
        let negative = describe(json!({"value": {
            "days": -1, "seconds": 86_399, "microseconds": 999_999
        }}));
        assert!(negative.is_err());
        trace!("normalizes_timedelta_fields: result=ok");
    }
}
