//! Pure argv and prompt-history validation for focused ACC launchers.

use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};

const SURROGATE_STRING: &str = "__kbw_surrogate_string__";

/// One ACC command-line request.
#[derive(Deserialize)]
struct ArgvRequest {
    action: String,
    title: String,
    session_id: String,
    #[serde(default)]
    json: bool,
}

/// Python-projected prompt-history values to validate.
#[derive(Deserialize)]
struct ValidationRequest {
    prompts: Value,
    turns: Value,
}

/// Run one focused-launcher operation.
/// Parameters: operation - argv or prompt-history validation; arguments - operation fields.
/// Returns: argv JSON, null after valid history, or the original validation error.
pub fn answer(operation: &str, arguments: Value) -> Result<Value, String> {
    match operation {
        "focused_launcher_argv" => {
            let request: ArgvRequest =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            trace!(
                "focused_launcher::argv: action={} json={}",
                request.action,
                request.json
            );
            Ok(json!(argv(&request)))
        }
        "focused_prompt_history_validate" => {
            let request: ValidationRequest =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            validate(&request)?;
            Ok(Value::Null)
        }
        _ => Err(format!("unknown focused-launcher operation {operation}")),
    }
}

/// Build an ACC argv without invoking a shell or process.
/// Parameters: request - action, optional title/session and JSON flag.
/// Returns: ordered argument values with session ID taking precedence.
fn argv(request: &ArgvRequest) -> Vec<&str> {
    let mut result = vec!["agent-command-center", request.action.as_str()];
    if !request.session_id.is_empty() {
        result.extend(["--session-id", request.session_id.as_str()]);
    } else if !request.title.is_empty() {
        result.extend(["--title", request.title.as_str()]);
    }
    if request.json {
        result.push("--json");
    }
    result
}

/// Validate projected prompt and turn shapes without changing callback objects.
/// Parameters: request - prompts and turns projected by the Python facade.
/// Returns: the original error category, or None when both shapes are valid.
fn validate(request: &ValidationRequest) -> Result<(), String> {
    if !string_list(&request.prompts) {
        return Err("invalid prompt-history response".to_owned());
    }
    let valid = request.turns.as_array().is_some_and(|turns| {
        turns.iter().all(|turn| {
            if is_string(turn) {
                return true;
            }
            let Some(object) = turn.as_object() else {
                return false;
            };
            let role = object.get("role").and_then(Value::as_str);
            matches!(role, Some("user") | Some("agent") | Some("work"))
                && object.get("text").is_some_and(is_string)
        })
    });
    if valid {
        Ok(())
    } else {
        Err("invalid conversation response".to_owned())
    }
}

/// Check a list containing only transported strings.
/// Parameters: value - projected JSON value.
/// Returns: true only for an array whose every item is a string or surrogate marker.
fn string_list(value: &Value) -> bool {
    value
        .as_array()
        .is_some_and(|items| items.iter().all(is_string))
}

/// Recognize real strings and the facade's lone-surrogate transport marker.
/// Parameters: value - projected JSON value.
/// Returns: whether the original Python value was a string.
fn is_string(value: &Value) -> bool {
    value.is_string()
        || value.as_object().is_some_and(|object| {
            object.len() == 1 && object.get(SURROGATE_STRING) == Some(&Value::Bool(true))
        })
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::json;

    /// Check session precedence, title/empty argv and JSON suffixes.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn builds_exact_acc_argv() {
        for (title, session_id, json_flag, expected) in [
            (
                "title",
                "session",
                false,
                json!([
                    "agent-command-center",
                    "transfer-window",
                    "--session-id",
                    "session"
                ]),
            ),
            (
                "AI ▶",
                "",
                false,
                json!(["agent-command-center", "transfer-window", "--title", "AI ▶"]),
            ),
            (
                "",
                "",
                false,
                json!(["agent-command-center", "transfer-window"]),
            ),
            (
                "title",
                "session",
                true,
                json!([
                    "agent-command-center",
                    "transfer-window",
                    "--session-id",
                    "session",
                    "--json"
                ]),
            ),
        ] {
            assert_eq!(
                answer(
                    "focused_launcher_argv",
                    json!({"action": "transfer-window", "title": title, "session_id": session_id, "json": json_flag}),
                )
                .unwrap(),
                expected
            );
        }
    }

    /// Check valid strings, roles, surrogate markers and ignored extra fields.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn accepts_original_prompt_history_shapes() {
        for turns in [
            json!([]),
            json!(["plain", {"role": "user", "text": "hello"}, {"role": "work", "text": "worked"}, {"role": "agent", "text": "done"}]),
            json!([{"role": "user", "text": {"__kbw_surrogate_string__": true}, "extra": null}]),
        ] {
            assert_eq!(
                answer(
                    "focused_prompt_history_validate",
                    json!({"prompts": ["one", {"__kbw_surrogate_string__": true}], "turns": turns}),
                )
                .unwrap(),
                json!(null)
            );
        }
    }

    /// Check original error categories and malformed operations.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn rejects_invalid_shapes_and_operations() {
        for (prompts, turns, expected) in [
            (json!(null), json!([]), "invalid prompt-history response"),
            (json!([1]), json!([]), "invalid prompt-history response"),
            (json!([]), json!(null), "invalid conversation response"),
            (
                json!([]),
                json!([{"role": "root", "text": "x"}]),
                "invalid conversation response",
            ),
            (
                json!([]),
                json!([{"role": "user", "text": 1}]),
                "invalid conversation response",
            ),
            (
                json!([]),
                json!([{"role": "user", "text": {"__kbw_non_string__": true}}]),
                "invalid conversation response",
            ),
        ] {
            assert_eq!(
                answer(
                    "focused_prompt_history_validate",
                    json!({"prompts": prompts, "turns": turns}),
                )
                .unwrap_err(),
                expected
            );
        }
        assert!(answer("focused_launcher_argv", json!({})).is_err());
        assert!(answer("focused_launcher_unknown", json!({})).is_err());
    }
}
