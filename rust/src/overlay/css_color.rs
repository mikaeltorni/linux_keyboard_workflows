//! CSS rgba formatting shared by overlay and corner-toast callers.
//!
//! Python owns value-to-text conversion so its arbitrary-precision integers and
//! float representation remain exact. This owner only constructs the CSS value.

use serde::Deserialize;
use serde_json::Value;

/// Four channel strings supplied by the Python facade.
#[derive(Deserialize)]
struct Rgba {
    red: String,
    green: String,
    blue: String,
    alpha: String,
}

/// Parse one CSS color request.
/// Parameters: arguments - red, green, blue and alpha strings.
/// Returns: the CSS rgba value, or an invalid-request error.
pub fn answer(arguments: Value) -> Result<Value, String> {
    let request: Rgba = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    Ok(Value::String(rgba(
        &request.red,
        &request.green,
        &request.blue,
        &request.alpha,
    )))
}

/// Construct one CSS rgba value without reinterpreting its channel text.
/// Parameters: red - red channel text; green - green channel text; blue - blue channel text; alpha - opacity text.
/// Returns: the comma-separated CSS rgba value.
fn rgba(red: &str, green: &str, blue: &str, alpha: &str) -> String {
    format!("rgba({red}, {green}, {blue}, {alpha})")
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::json;

    /// Check ordinary and boundary channel text through the native operation.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn formats_rgba_without_reinterpreting_channel_text() {
        for (arguments, expected) in [
            (
                json!({"red": "150", "green": "82", "blue": "12", "alpha": "0.94"}),
                "rgba(150, 82, 12, 0.94)",
            ),
            (
                json!({"red": "0", "green": "0", "blue": "0", "alpha": "0.0"}),
                "rgba(0, 0, 0, 0.0)",
            ),
            (
                json!({
                    "red": "-1",
                    "green": "1208925819614629174706176",
                    "blue": "7",
                    "alpha": "1e-07"
                }),
                "rgba(-1, 1208925819614629174706176, 7, 1e-07)",
            ),
            (
                json!({"red": "9", "green": "8", "blue": "7", "alpha": "1e+20"}),
                "rgba(9, 8, 7, 1e+20)",
            ),
        ] {
            assert_eq!(answer(arguments).unwrap(), json!(expected));
        }
    }

    /// Check malformed native requests instead of silently inventing channels.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn rejects_missing_or_non_string_channels() {
        assert!(answer(json!({"red": "1", "green": "2", "blue": "3"})).is_err());
        assert!(answer(json!({"red": 1, "green": "2", "blue": "3", "alpha": "0.94"})).is_err());
    }
}
