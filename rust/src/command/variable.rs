//! Expand configured command variables without changing the public Python facade.

use regex::RegexBuilder;
use serde::{Deserialize, Serialize};
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;

/// The binding fields needed to construct an expansion payload.
#[derive(Deserialize)]
struct Binding {
    sequence: String,
    action: String,
    path: Option<String>,
    command: Option<String>,
}

/// Text and separator behavior for one expandable sequence.
#[derive(Serialize, Deserialize)]
struct Payload {
    text: String,
    separates_following_command: bool,
}

/// Binding list supplied during facade initialization.
#[derive(Deserialize)]
struct PayloadsRequest {
    bindings: Vec<Binding>,
}

/// One public expansion request.
#[derive(Deserialize)]
struct ExpandRequest {
    prefix: String,
    command_text: String,
    payloads: BTreeMap<String, Payload>,
}

/// Parse and run one command-variable operation.
/// Parameters: operation - payloads or expand; arguments - operation JSON fields.
/// Returns: a payload map or expanded command, or an invalid-request error.
pub fn answer(operation: &str, arguments: Value) -> Result<Value, String> {
    match operation {
        "command_variable_payloads" => {
            let request: PayloadsRequest =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            Ok(payload_map(&request.bindings))
        }
        "command_variable_expand" => {
            let request: ExpandRequest =
                serde_json::from_value(arguments).map_err(|error| error.to_string())?;
            Ok(Value::String(expand(
                &request.command_text,
                &request.prefix,
                &request.payloads,
            )?))
        }
        _ => Err(format!("unknown command-variable operation {operation}")),
    }
}

/// Build the lower-cased sequence payload map, keeping the last duplicate.
/// Parameters: bindings - configured bindings in their original order.
/// Returns: a JSON object keyed by lower-cased sequence.
fn payload_map(bindings: &[Binding]) -> Value {
    let mut payloads = Map::new();
    for binding in bindings {
        if let Some(payload) = payload_for(binding) {
            payloads.insert(binding.sequence.to_lowercase(), json!(payload));
        }
    }
    Value::Object(payloads)
}

/// Validate and construct one binding's expansion payload.
/// Parameters: binding - one configured binding.
/// Returns: its textual payload, or None when the action or payload is ineligible.
fn payload_for(binding: &Binding) -> Option<Payload> {
    match binding.action.as_str() {
        "change_directory" => binding
            .path
            .as_ref()
            .filter(|path| !path.is_empty())
            .map(|path| Payload {
                text: format!("cd {path}"),
                separates_following_command: true,
            }),
        "type_command" => binding
            .command
            .as_ref()
            .filter(|command| !command.is_empty())
            .map(|command| Payload {
                text: command.clone(),
                separates_following_command: false,
            }),
        _ => None,
    }
}

/// Append a literal using Python re.IGNORECASE's special ASCII equivalence sets.
/// Rust regex uses Unicode simple folding, which omits U+0130 and U+0131.
/// Explicit local classes add Python's exact sets without changing other characters.
/// Parameters: pattern - destination regex; literal - unescaped configured prefix.
/// Returns: None.
fn push_python_literal(pattern: &mut String, literal: &str) {
    for character in literal.chars() {
        let equivalence_class = match character {
            'i' | 'I' | 'İ' | 'ı' => Some("[iIİı]"),
            's' | 'S' | 'ſ' => Some("[sSſ]"),
            'k' | 'K' | 'K' => Some("[kKK]"),
            _ => None,
        };
        if let Some(class) = equivalence_class {
            pattern.push_str("(?-i:");
            pattern.push_str(class);
            pattern.push(')');
        } else {
            pattern.push_str(&regex::escape(&character.to_string()));
        }
    }
}

/// Expand every matching variable from left to right in the original text.
/// Parameters: command_text - raw command; prefix - literal variable prefix; payloads - sequence map.
/// Returns: the expanded command, or a regex construction error.
fn expand(
    command_text: &str,
    prefix: &str,
    payloads: &BTreeMap<String, Payload>,
) -> Result<String, String> {
    let mut source = String::new();
    push_python_literal(&mut source, prefix);
    source.push_str("((?-i:[a-zA-Z0-9İıſK])+)");
    let pattern = RegexBuilder::new(&source)
        .case_insensitive(true)
        .build()
        .map_err(|error| error.to_string())?;
    let mut result = String::with_capacity(command_text.len());
    let mut last = 0;
    for captures in pattern.captures_iter(command_text) {
        let whole = captures.get(0).expect("the complete match exists");
        let sequence = captures
            .get(1)
            .expect("the sequence capture exists")
            .as_str()
            .to_lowercase();
        result.push_str(&command_text[last..whole.start()]);
        if let Some(payload) = payloads.get(&sequence) {
            result.push_str(&payload.text);
            if should_insert_separator(command_text, whole.end(), payload) {
                result.push_str(" &&");
            }
        } else {
            result.push_str(whole.as_str());
        }
        last = whole.end();
    }
    result.push_str(&command_text[last..]);
    Ok(result)
}

/// Validate whether a cd payload needs a separator before trailing text.
/// Parameters: command_text - original command; end - variable match end; payload - matched payload.
/// Returns: true only for a cd payload followed by non-separator command text.
fn should_insert_separator(command_text: &str, end: usize, payload: &Payload) -> bool {
    if !payload.separates_following_command {
        return false;
    }
    let following = &command_text[end..];
    if following.trim().is_empty() {
        return false;
    }
    let next = following.trim_start_matches(|character| matches!(character, ' ' | '\t'));
    const SEPARATORS: [&str; 6] = ["&&", "||", ";", "|", "&", "\n"];
    !SEPARATORS
        .iter()
        .any(|separator| next.starts_with(separator))
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::{json, Value};

    /// Build a shared payload map through the native operation.
    /// Parameters: none.
    /// Returns: the native payload map used by expansion tests.
    fn payloads() -> Value {
        answer(
            "command_variable_payloads",
            json!({"bindings": [
                {"sequence": "CAT", "action": "change_directory", "path": "/home/mk/projects/linux_automatic_window_tiling", "command": null},
                {"sequence": "par", "action": "type_command", "path": null, "command": "systemctl --user restart phrase-automation-tmux.service"},
                {"sequence": "tn", "action": "transform_clipboard_name", "path": null, "command": null},
                {"sequence": "dup", "action": "type_command", "path": null, "command": "first"},
                {"sequence": "dup", "action": "type_command", "path": null, "command": "second"},
                {"sequence": "empty", "action": "change_directory", "path": "", "command": null}
            ]}),
        )
        .unwrap()
    }

    /// Check payload eligibility, lower-casing and duplicate replacement.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn maps_only_eligible_payloads_and_keeps_the_last_duplicate() {
        let result = payloads();
        assert_eq!(result.as_object().unwrap().len(), 3);
        assert_eq!(
            result["cat"]["text"],
            "cd /home/mk/projects/linux_automatic_window_tiling"
        );
        assert_eq!(result["cat"]["separates_following_command"], true);
        assert_eq!(result["dup"]["text"], "second");
        assert!(result.get("tn").is_none());
        assert!(result.get("empty").is_none());
    }

    /// Check ordinary expansion, unknown tokens and separator boundaries.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn expands_commands_and_preserves_separator_boundaries() {
        let cd = "cd /home/mk/projects/linux_automatic_window_tiling";
        let par = "systemctl --user restart phrase-automation-tmux.service";
        let cases = [
            ("§cat && ls", format!("{cd} && ls")),
            ("§cat ls -la", format!("{cd} && ls -la")),
            ("§cat", cd.to_owned()),
            ("§par", par.to_owned()),
            ("§par --recent", format!("{par} --recent")),
            ("§cat && §par", format!("{cd} && {par}")),
            ("§cat §par", format!("{cd} && {par}")),
            ("§nope && ls", "§nope && ls".to_owned()),
            ("§tn", "§tn".to_owned()),
            ("ls -la", "ls -la".to_owned()),
            ("§catx", "§catx".to_owned()),
            ("§cat&&ls", format!("{cd}&&ls")),
            ("§cat\tls", format!("{cd} &&\tls")),
            ("§CAT ls", format!("{cd} && ls")),
            ("§cat\nls", format!("{cd}\nls")),
            ("", String::new()),
        ];
        for (command, expected) in cases {
            let arguments = json!({
                "prefix": "§",
                "command_text": command,
                "payloads": payloads(),
            });
            assert_eq!(
                answer("command_variable_expand", arguments).unwrap(),
                json!(expected),
                "command={command:?}"
            );
        }
    }

    /// Check literal prefixes and Unicode case-fold behavior.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn honors_literal_prefixes_and_unicode_case_folding() {
        for (command, expected) in [
            (
                ".par",
                "systemctl --user restart phrase-automation-tmux.service",
            ),
            ("xpar", "xpar"),
        ] {
            let arguments = json!({
                "prefix": ".",
                "command_text": command,
                "payloads": payloads(),
            });
            assert_eq!(
                answer("command_variable_expand", arguments).unwrap(),
                json!(expected)
            );
        }
        for (sequence, token, expected) in [
            ("k", "§K", "payload"),
            ("s", "§ſ", "§ſ"),
            ("ſ", "§ſ", "payload"),
            ("i", "§İ", "§İ"),
            ("i\u{0307}", "§İ", "payload"),
            ("İ", "§İ", "payload"),
            ("i", "§ı", "§ı"),
            ("ı", "§ı", "payload"),
            ("aı", "§Aı", "payload"),
            ("ä", "§ä", "§ä"),
        ] {
            let payloads = answer(
                "command_variable_payloads",
                json!({"bindings": [{
                    "sequence": sequence,
                    "action": "type_command",
                    "path": null,
                    "command": "payload"
                }]}),
            )
            .unwrap();
            let arguments = json!({
                "prefix": "§",
                "command_text": token,
                "payloads": payloads,
            });
            assert_eq!(
                answer("command_variable_expand", arguments).unwrap(),
                json!(expected),
                "sequence={sequence:?} token={token:?}"
            );
        }
        for (prefix, command) in [
            ("i", "İpar"),
            ("i", "ıpar"),
            ("İ", "ipar"),
            ("ı", "Ipar"),
            ("s", "ſpar"),
            ("ſ", "Spar"),
            ("k", "Kpar"),
            ("K", "Kpar"),
            ("ä", "Äpar"),
        ] {
            let arguments = json!({
                "prefix": prefix,
                "command_text": command,
                "payloads": payloads(),
            });
            assert_eq!(
                answer("command_variable_expand", arguments).unwrap(),
                json!("systemctl --user restart phrase-automation-tmux.service"),
                "prefix={prefix:?} command={command:?}"
            );
        }
    }

    /// Check malformed requests and unknown operations fail closed.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn rejects_malformed_requests_and_unknown_operations() {
        assert!(answer("command_variable_payloads", json!({})).is_err());
        assert!(answer(
            "command_variable_expand",
            json!({"prefix": "§", "command_text": "§cat"})
        )
        .is_err());
        assert!(answer("command_variable_unknown", json!({})).is_err());
    }
}
