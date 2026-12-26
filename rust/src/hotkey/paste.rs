//! Shell-command preparation for synthetic paste.

use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};

/// Commands returned by the generation worker.
#[derive(Deserialize)]
struct Commands {
    commands: Vec<String>,
}

/// Parse and join commands for paste.
/// Parameters: arguments - JSON command list.
/// Returns: the joined command text or an invalid-request error.
pub fn answer(arguments: Value) -> Result<Value, String> {
    trace!("paste::answer: arguments=<private>");
    let request: Commands = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = join(&request.commands);
    trace!("paste::answer: result=<private> chars={}", result.len());
    Ok(json!(result))
}

/// Join separate commands with a separator the key emitter can type.
/// Parameters: commands - private shell command strings.
/// Returns: commands separated by ` &&`, or an empty string for no commands.
fn join(commands: &[String]) -> String {
    trace!("paste::join: commands=<private> count={}", commands.len());
    let result = commands.join(" && ");
    trace!("paste::join: result=<private> chars={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::answer;
    use serde_json::json;

    /// Check empty, single, multiple and Unicode command lists.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn joins_only_separate_commands() {
        for (commands, expected) in [
            (json!([]), ""),
            (json!(["echo ▶"]), "echo ▶"),
            (json!(["ls -la", "pwd"]), "ls -la && pwd"),
            (json!(["echo ▶", "pwd"]), "echo ▶ && pwd"),
        ] {
            assert_eq!(
                answer(json!({"commands": commands})).unwrap(),
                json!(expected)
            );
        }
        assert!(answer(json!({"commands": "pwd"})).is_err());
    }
}
