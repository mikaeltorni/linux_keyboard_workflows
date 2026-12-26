//! Newline-delimited overlay text encoding.
//!
//! These helpers stay silent because their callers run on the grabbed input thread.

use serde::Deserialize;
use serde_json::Value;

/// One text payload from the Python facade.
#[derive(Deserialize)]
struct Text {
    text: String,
}

/// Parse and run one overlay protocol operation.
/// Parameters: operation - escape or unescape; arguments - JSON text payload.
/// Returns: the transformed text or an invalid-request error.
pub fn answer(operation: &str, arguments: Value) -> Result<Value, String> {
    let request: Text = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = match operation {
        "overlay_escape" => escape(&request.text),
        "overlay_unescape" => unescape(&request.text),
        _ => return Err(format!("unknown overlay protocol operation {operation}")),
    };
    Ok(Value::String(result))
}

/// Encode backslashes and newlines so text occupies one protocol line.
/// Parameters: text - raw Unicode payload.
/// Returns: the escaped single-line payload.
pub fn escape(text: &str) -> String {
    let mut result = String::with_capacity(text.len());
    for character in text.chars() {
        match character {
            '\\' => result.push_str("\\\\"),
            '\n' => result.push_str("\\n"),
            _ => result.push(character),
        }
    }
    result
}

/// Decode one payload without interpreting unknown escape pairs.
/// Parameters: text - escaped single-line payload.
/// Returns: the original Unicode text, preserving unknown and trailing backslashes.
pub fn unescape(text: &str) -> String {
    let mut result = String::with_capacity(text.len());
    let mut characters = text.chars().peekable();
    while let Some(character) = characters.next() {
        if character == '\\' {
            match characters.peek() {
                Some('n') => {
                    characters.next();
                    result.push('\n');
                    continue;
                }
                Some('\\') => {
                    characters.next();
                    result.push('\\');
                    continue;
                }
                _ => {}
            }
        }
        result.push(character);
    }
    result
}

#[cfg(test)]
mod tests {
    use super::{answer, escape, unescape};
    use serde_json::json;

    /// Check Unicode round trips and preservation of unrecognized escapes.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn protocol_preserves_text_and_unknown_escapes() {
        for text in [
            "plain",
            "a\nb\nc",
            "line1\nline2\n▶ selected",
            r"echo 'a\nb'",
            "ends\\",
        ] {
            assert_eq!(unescape(&escape(text)), text);
        }
        assert_eq!(escape("a\nb"), r"a\nb");
        assert_eq!(unescape("keep\\qand\\"), "keep\\qand\\");
        assert_eq!(
            answer("overlay_escape", json!({"text": "a\nb"})).unwrap(),
            json!(r"a\nb")
        );
        assert!(answer("overlay_escape", json!({})).is_err());
    }
}
