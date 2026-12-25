//! Keyboard shortcuts read from the configuration and found in the projects folder.

pub mod bind;
pub mod command;
pub mod discover;
pub mod features;
pub mod listing;
pub mod load;
pub mod sequence;

use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::Value;

/// One shortcut and what it does.
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
pub struct Binding {
    pub sequence: String,
    pub action: String,
    pub description: String,
    pub path: Option<String>,
    pub command: Option<String>,
    pub append_enter: bool,
    pub project_name: Option<String>,
    pub group: Option<String>,
    pub sound: Option<String>,
    pub overlay_color: Option<String>,
    pub script: Option<String>,
    pub base_dir: Option<String>,
    pub skip_clean_git_for_commands: Vec<String>,
}

impl Binding {
    /// Read one configured shortcut.
    ///
    /// Parameters: entry - item of the configuration's `bindings` list.
    /// Returns: the shortcut, or nothing when a value its action needs is missing.
    pub fn parse(entry: &Value) -> Option<Self> {
        trace!("Binding::parse: entry={entry}");
        let text = |name: &str| entry.get(name).and_then(Value::as_str).map(str::to_owned);
        let filled = |name: &str| text(name).filter(|value| !value.is_empty());
        let sequence = filled("sequence")?.to_lowercase();
        let action = filled("action")?;
        let required = match action.as_str() {
            "change_directory" => Some("path"),
            "type_command" | "launch_command" => Some("command"),
            "command_overlay" => Some("script"),
            // Removed action that old configurations may still name.
            "toggle_speech_to_text" => return None,
            _ => None,
        };
        if let Some(name) = required {
            filled(name)?;
        }
        let path = match text("path") {
            Some(path) if action == "change_directory" => Some(load::existing_checkout(path)),
            other => other,
        };
        let skipped = entry.get("skip_clean_git_for_commands").and_then(Value::as_array);
        let result = Self {
            description: filled("description").unwrap_or_else(|| sequence.clone()),
            path,
            command: text("command"),
            append_enter: entry.get("append_enter").and_then(Value::as_bool).unwrap_or_default(),
            project_name: text("project_name"),
            group: text("group"),
            sound: text("sound"),
            overlay_color: text("overlay_color"),
            script: text("script"),
            base_dir: text("base_dir"),
            skip_clean_git_for_commands: skipped
                .into_iter()
                .flatten()
                .filter_map(Value::as_str)
                .filter(|command| !command.is_empty())
                .map(str::to_owned)
                .collect(),
            sequence,
            action,
        };
        trace!("Binding::parse: result={result:?}");
        Some(result)
    }

    /// Build a shortcut that opens a folder.
    ///
    /// Parameters: sequence - keys; description - shown text; path - folder; name - project name.
    /// Returns: the shortcut.
    pub fn folder(sequence: &str, description: &str, path: &str, name: Option<&str>) -> Self {
        trace!("Binding::folder: sequence={sequence} path={path} name={name:?}");
        let result = Self {
            sequence: sequence.to_lowercase(),
            action: "change_directory".into(),
            description: description.into(),
            path: Some(path.into()),
            project_name: name.map(str::to_owned),
            ..Self::default()
        };
        trace!("Binding::folder: result={result:?}");
        result
    }
}
