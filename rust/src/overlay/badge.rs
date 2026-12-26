//! Private-use marker transport for the overlay sync badge.
//!
//! These helpers stay silent because their callers include the grabbed input thread.

use serde::Deserialize;
use serde_json::{json, Value};

const MARKER: &str = "\u{e007}";

/// One payload and its optional badge.
#[derive(Deserialize)]
struct Inject {
    text: String,
    badge: String,
}

/// One payload to inspect.
#[derive(Deserialize)]
struct Extract {
    text: String,
}

/// Parse and run one sync-badge operation.
/// Parameters: operation - inject or extract; arguments - JSON payload fields.
/// Returns: injected text or a badge/remainder pair, or an invalid-request error.
pub fn answer(operation: &str, arguments: Value) -> Result<Value, String> {
    match operation {
        "overlay_badge_marker" => Ok(json!(MARKER)),
        "overlay_badge_inject" => {
            let request: Inject =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            Ok(json!(inject(&request.text, &request.badge)))
        }
        "overlay_badge_extract" => {
            let request: Extract =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            let (badge, remainder) = extract(&request.text);
            Ok(json!([badge, remainder]))
        }
        _ => Err(format!("unknown sync-badge operation {operation}")),
    }
}

/// Prepend a nonempty badge on its own marker line.
/// Parameters: text - original payload; badge - private status text.
/// Returns: the original text for an empty badge, otherwise marker, badge, newline and text.
fn inject(text: &str, badge: &str) -> String {
    if badge.is_empty() {
        return text.to_owned();
    }
    format!("{MARKER}{badge}\n{text}")
}

/// Remove one leading marker line without changing the remaining payload.
/// Parameters: text - payload that may carry a badge.
/// Returns: optional badge and the remaining text.
fn extract(text: &str) -> (Option<String>, String) {
    let Some(rest) = text.strip_prefix(MARKER) else {
        return (None, text.to_owned());
    };
    if let Some(newline) = rest.find('\n') {
        return (
            Some(rest[..newline].to_owned()),
            rest[newline + 1..].to_owned(),
        );
    }
    (Some(rest.to_owned()), String::new())
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::json;

    /// Check injection, extraction and Unicode round trips through public operations.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn transports_marker_badges_without_changing_body() {
        let marker = "\u{e007}";
        assert_eq!(
            answer("overlay_badge_marker", json!({})).unwrap(),
            json!(marker)
        );
        assert_eq!(
            answer(
                "overlay_badge_inject",
                json!({"text": "body", "badge": "synced 3h"})
            )
            .unwrap(),
            json!(format!("{marker}synced 3h\nbody"))
        );
        assert_eq!(
            answer("overlay_badge_inject", json!({"text": "body", "badge": ""})).unwrap(),
            json!("body")
        );
        for (text, expected) in [
            ("plain text".to_owned(), json!([null, "plain text"])),
            (String::new(), json!([null, ""])),
            (format!("{marker}synced 1h"), json!(["synced 1h", ""])),
            (format!("{marker}\nbody"), json!(["", "body"])),
        ] {
            assert_eq!(
                answer("overlay_badge_extract", json!({"text": text})).unwrap(),
                expected
            );
        }
        let injected = answer(
            "overlay_badge_inject",
            json!({"text": "📝 notes\n▶ sel", "badge": "↑2 5m"}),
        )
        .unwrap();
        assert_eq!(
            answer("overlay_badge_extract", json!({"text": injected})).unwrap(),
            json!(["↑2 5m", "📝 notes\n▶ sel"])
        );
        assert!(answer("overlay_badge_extract", json!({})).is_err());
    }
}
