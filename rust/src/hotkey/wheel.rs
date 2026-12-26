//! Vertical wheel classification for the grabbed input thread.
//!
//! This path stays silent so classification cannot delay input forwarding.

use serde::Deserialize;
use serde_json::{json, Value};

const EV_REL: i32 = 0x02;
const REL_WHEEL: i32 = 0x08;

/// Typed fields read from one evdev event by the Python facade.
#[derive(Deserialize)]
struct Event {
    event_type: i32,
    code: i32,
    value: i32,
}

/// Parse and classify one wheel event.
/// Parameters: arguments - JSON event type, code and value.
/// Returns: up, down or null, or an invalid-request error.
pub fn answer(arguments: Value) -> Result<Value, String> {
    let event: Event = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    Ok(json!(classify(event.event_type, event.code, event.value)))
}

/// Map a vertical wheel delta to list-navigation direction.
/// Parameters: event_type - evdev event class; code - relative axis; value - signed delta.
/// Returns: up for positive, down for negative, or None for other events and zero.
fn classify(event_type: i32, code: i32, value: i32) -> Option<&'static str> {
    if event_type != EV_REL || code != REL_WHEEL || value == 0 {
        return None;
    }
    Some(if value > 0 { "up" } else { "down" })
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::{json, Value};

    /// Check every public wheel-direction result through the typed operation.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn classifies_wheel_deltas_and_ignores_other_events() {
        for (event_type, code, value, expected) in [
            (0x02, 0x08, 1, json!("up")),
            (0x02, 0x08, 120, json!("up")),
            (0x02, 0x08, -1, json!("down")),
            (0x02, 0x08, -120, json!("down")),
            (0x02, 0x08, 0, Value::Null),
            (0x02, 0x06, 1, Value::Null),
            (0x01, 0x08, 1, Value::Null),
        ] {
            let actual = answer(json!({
                "event_type": event_type,
                "code": code,
                "value": value,
            }))
            .unwrap();
            assert_eq!(actual, expected, "event=({event_type}, {code}, {value})");
        }
        assert!(answer(json!({"event_type": 0x02})).is_err());
    }
}
