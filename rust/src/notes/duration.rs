//! Notification and schedule durations shared by note editing and reading.
mod unicode_digit;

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
    max_digits: Option<usize>,
    unicode_version: Option<String>,
}

/// Parse the stored HH:MM:SS representation without wrapping long hours.
/// Parameters: tables - explicit Unicode version tables; value - duration text;
/// max_digits - active Python integer-string limit.
/// Returns: nonnegative total microseconds or the first format error.
fn parse(tables: unicode_digit::Tables, value: &str, max_digits: usize) -> Outcome<i128> {
    trace!("duration::parse: value={value:?} max_digits={max_digits}");
    let parts: Vec<_> = value.split(':').collect();
    if parts.len() != 3
        || parts
            .iter()
            .any(|part| !unicode_digit::is_digit(tables, part))
    {
        return Err("notify_before must be HH:MM:SS".into());
    }
    let numbers = parts
        .iter()
        .map(|part| unicode_digit::decimal(tables, part, max_digits))
        .collect::<Outcome<Vec<_>>>()?;
    if numbers[1].at_least("60") || numbers[2].at_least("60") {
        return Err("notify_before minutes and seconds must be 0-59".into());
    }
    let hours = &numbers[0];
    if hours.at_least("51539607552") {
        return Err("overflow:Python int too large to convert to C int".into());
    }
    if hours.at_least("24000000000") {
        let days = hours.bounded() / 24;
        return Err(format!(
            "overflow:days={days}; must have magnitude <= 999999999"
        ));
    }
    let seconds = hours.bounded() * 3600 + numbers[1].bounded() * 60 + numbers[2].bounded();
    let result = i128::from(seconds) * MICROSECONDS;
    trace!("duration::parse: result={result}");
    Ok(result)
}

/// Format a duration through Python timedelta.total_seconds() float semantics.
/// Parameters: microseconds - nonnegative exact total duration.
/// Returns: canonical HH:MM:SS text or a float conversion error.
fn canonical(microseconds: i128) -> Outcome<String> {
    trace!("duration::canonical: microseconds={microseconds}");
    let whole = microseconds / MICROSECONDS;
    let fraction = microseconds % MICROSECONDS;
    let decimal = format!("{whole}.{fraction:06}");
    let seconds = decimal
        .parse::<f64>()
        .map_err(|_| "notify_before is out of range")?
        .trunc() as i128;
    let hours = seconds / 3600;
    let minutes = seconds / 60 % 60;
    let seconds = seconds % 60;
    let result = format!("{hours:02}:{minutes:02}:{seconds:02}");
    trace!("duration::canonical: result={result}");
    Ok(result)
}

/// Parse or normalize one string or Python timedelta representation.
/// Parameters: arguments - object containing text or timedelta day fields.
/// Returns: total microseconds and canonical duration text.
pub fn describe(arguments: Value) -> Outcome<Value> {
    trace!("duration::describe: arguments=<duration>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let Request {
        value,
        max_digits,
        unicode_version,
    } = request;
    let microseconds = match value {
        Input::Text(value) => {
            let version = unicode_version.ok_or("missing Unicode version")?;
            let tables = unicode_digit::for_version(&version)?;
            parse(tables, &value, max_digits.unwrap_or(4300))?
        }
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
        "canonical": canonical(microseconds)?,
    });
    trace!("duration::describe: result={result}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Describe text with an explicit Unicode data version.
    /// Parameters: value - duration text; version - Unicode data version.
    /// Returns: native duration result or error.
    fn describe_version(value: &str, version: &str) -> Outcome<Value> {
        trace!("tests::describe_version: version={version} value={value:?}");
        let result = describe(json!({"value": value, "unicode_version": version}));
        trace!("tests::describe_version: result={result:?}");
        result
    }

    /// Describe text using the explicit Unicode 16.0 tables.
    /// Parameters: value - duration text.
    /// Returns: native duration result or error.
    fn describe_text(value: &str) -> Outcome<Value> {
        trace!("tests::describe_text: value={value:?}");
        let result = describe_version(value, "16.0.0");
        trace!("tests::describe_text: result={result:?}");
        result
    }

    /// Verify text parsing and unwrapped canonical hours.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn parses_and_formats_text() {
        trace!("parses_and_formats_text: parameters=none");
        let result = describe_text("100:02:03").unwrap();
        assert_eq!(result["microseconds"], json!(360_123_000_000_i128));
        assert_eq!(result["canonical"], "100:02:03");
        for value in ["1:2", "00:60:00", "00:00:60", "-01:00:00"] {
            assert!(describe_text(value).is_err(), "accepted {value}");
        }
        trace!("parses_and_formats_text: result=ok");
    }

    /// Verify explicit Unicode-version decimal acceptance and malformed-input rejection.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn parses_versioned_unicode_decimal_digits_only() {
        trace!("parses_versioned_unicode_decimal_digits_only: parameters=none");
        let result = describe_text("００:００:۰۱").unwrap();
        assert_eq!(result["microseconds"], json!(1_000_000_i128));
        assert_eq!(result["canonical"], "00:00:01");
        let range = describe_text("００:６０:００");
        assert_eq!(
            range.unwrap_err(),
            "notify_before minutes and seconds must be 0-59"
        );
        assert!(describe_text("００:００:²0").is_err());
        for character in ["\u{1CCF0}", "\u{1E5F1}", "\u{10D40}"] {
            let value = format!("{character}:00:00");
            assert_eq!(
                describe_version(&value, "15.0.0").unwrap_err(),
                "notify_before must be HH:MM:SS"
            );
            assert_eq!(
                describe_version(&value, "15.1.0").unwrap_err(),
                "notify_before must be HH:MM:SS"
            );
            assert_eq!(
                describe_version(&value, "16.0.0").unwrap()["canonical"],
                "00:00:00"
            );
        }
        assert_eq!(
            describe(json!({"value": "1:00:00"})).unwrap_err(),
            "missing Unicode version"
        );
        assert_eq!(
            describe_version("1:00:00", "17.0.0").unwrap_err(),
            "unsupported Unicode version 17.0.0; expected 15.0.0, 15.1.0, or 16.0.0"
        );
        trace!("parses_versioned_unicode_decimal_digits_only: result=ok");
    }

    /// Verify arbitrary-length overflow classification and conversion/range priority.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn classifies_overflow_after_conversion_and_range_checks() {
        trace!("classifies_overflow_after_conversion_and_range_checks: parameters=none");
        let day = describe_text("24000000000:00:00").unwrap_err();
        assert_eq!(
            day,
            "overflow:days=1000000000; must have magnitude <= 999999999"
        );
        let huge = "1000000000000000000000000000000000000000";
        let enormous = format!("{huge}:00:00");
        for value in ["51539607552:00:00", enormous.as_str()] {
            assert_eq!(
                describe_text(value).unwrap_err(),
                "overflow:Python int too large to convert to C int"
            );
        }
        for value in [format!("{huge}:60:00"), format!("{huge}:00:60")] {
            assert_eq!(
                describe_text(&value).unwrap_err(),
                "notify_before minutes and seconds must be 0-59"
            );
        }
        assert!(describe_text(&format!("{huge}:60:²0")).is_err());
        let limited = "1".repeat(4301);
        assert_eq!(
            describe(json!({
                "value": format!("{limited}:60:00"),
                "max_digits": 4300,
                "unicode_version": "16.0.0"
            }))
                .unwrap_err(),
            "Exceeds the limit (4300 digits) for integer string conversion: value has 4301 digits; use sys.set_int_max_str_digits() to increase the limit"
        );
        assert_eq!(
            describe(json!({
                "value": format!("{limited}:00:00"),
                "max_digits": 0,
                "unicode_version": "16.0.0"
            }))
            .unwrap_err(),
            "overflow:Python int too large to convert to C int"
        );
        trace!("classifies_overflow_after_conversion_and_range_checks: result=ok");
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
        let rounded = describe(json!({"value": {
            "days": 500_000, "seconds": 86_399, "microseconds": 999_999
        }}))
        .unwrap();
        assert_eq!(rounded["canonical"], "12000024:00:00");
        let down = describe(json!({"value": {
            "days": 546_728_521, "seconds": 20_261, "microseconds": 998_396
        }}))
        .unwrap();
        assert_eq!(down["canonical"], "13121484509:37:42");
        let up = describe(json!({"value": {
            "days": 555_175_226, "seconds": 67_988, "microseconds": 992_646
        }}))
        .unwrap();
        assert_eq!(up["canonical"], "13324205442:53:08");
        let maximum = describe(json!({"value": {
            "days": 999_999_999, "seconds": 86_399, "microseconds": 999_999
        }}))
        .unwrap();
        assert_eq!(maximum["canonical"], "24000000000:00:00");
        let negative = describe(json!({"value": {
            "days": -1, "seconds": 86_399, "microseconds": 999_999
        }}));
        assert!(negative.is_err());
        trace!("normalizes_timedelta_fields: result=ok");
    }
}
