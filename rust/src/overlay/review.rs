//! Pure helpers shared by the review overlay and its input listener.

use super::decimal;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Number, Value};
use sha2::{Digest, Sha256};
use std::str::FromStr;

/// Desktop runtime directory supplied by Python.
#[derive(Deserialize)]
struct Runtime {
    runtime: String,
}

/// Monitor dimension supplied as an arbitrary-precision JSON number.
#[derive(Deserialize)]
struct Inset {
    pixels: Number,
}

/// Parse and derive the review listener's abstract socket address.
/// Parameters: arguments - JSON runtime directory.
/// Returns: the abstract address or an invalid-request error.
pub fn answer(arguments: Value) -> Result<Value, String> {
    trace!("review::answer: arguments=<private>");
    let request: Runtime = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = address(&request.runtime);
    trace!("review::answer: result=<private> chars={}", result.len());
    Ok(json!(result))
}

/// Compute a review inset without narrowing arbitrary-precision integers.
/// Parameters: arguments - JSON object containing a numeric `pixels` field.
/// Returns: the exact floor quotient as a JSON number or an invalid-request error.
pub fn inset_answer(arguments: Value) -> Result<Value, String> {
    trace!("review::inset_answer: arguments=<private>");
    let request: Inset = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = decimal::review_inset(&request.pixels.to_string())?;
    let result = Number::from_str(&result).map_err(|error| error.to_string())?;
    trace!("review::inset_answer: result=<private>");
    Ok(Value::Number(result))
}

/// Hash runtime path bytes into this desktop's abstract listener name.
/// Parameters: runtime - desktop runtime directory.
/// Returns: NUL-prefixed abstract socket address with a SHA-256 suffix.
fn address(runtime: &str) -> String {
    trace!("review::address: runtime=<private> bytes={}", runtime.len());
    let digest = Sha256::digest(runtime.as_bytes());
    let hash = digest
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect::<Vec<_>>()
        .join("");
    let result = format!("\0acc-terminal-review-{hash}");
    trace!("review::address: result=<private> chars={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::{answer, inset_answer};
    use serde_json::{json, Number, Value};
    use std::str::FromStr;

    /// Check independently computed SHA-256 addresses and malformed input.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn hashes_runtime_path_bytes() {
        for (runtime, hash) in [
            (
                "/run/user/1000",
                "be8b8e10e9c3e9e6c46d39553d6cdaaeb1bd28c51b3ab552092cf7c15d289a23",
            ),
            (
                "/tmp/review-📝",
                "d95ca3dc5ac5e639337826881b0dc3df1d4d4e788941422b08156d0c77a39a5e",
            ),
        ] {
            assert_eq!(
                answer(json!({"runtime": runtime})).unwrap(),
                json!(format!("\0acc-terminal-review-{hash}"))
            );
        }
        assert!(answer(json!({})).is_err());
    }

    /// Check arbitrary-precision Number text through the integration boundary.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn computes_arbitrary_precision_review_insets() {
        for (input, expected) in [
            ("0", "0"),
            ("25", "1"),
            ("-26", "-1"),
            (
                "10000000000000000000000000000000000000007",
                "200000000000000000000000000000000000000",
            ),
            (
                "-10000000000000000000000000000000000000007",
                "-200000000000000000000000000000000000000",
            ),
            (
                "1461501637330902918203684832716283019655932542979",
                "29230032746618058364073696654325660393118650860",
            ),
            (
                "-1461501637330902918203684832716283019655932542979",
                "-29230032746618058364073696654325660393118650860",
            ),
        ] {
            let pixels = Number::from_str(input).unwrap();
            let expected = Number::from_str(expected).unwrap();
            assert_eq!(
                inset_answer(json!({"pixels": pixels})).unwrap(),
                Value::Number(expected),
                "input={input}"
            );
        }
        assert!(inset_answer(json!({})).is_err());
        assert!(inset_answer(json!({"pixels": 1.5})).is_err());
    }
}
