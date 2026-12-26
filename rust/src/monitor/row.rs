//! Agent and session records, read leniently because several programs write them.

use crate::trace;
use serde::de::{DeserializeOwned, IgnoredAny, MapAccess, SeqAccess, Visitor, value::MapAccessDeserializer};
use serde::{Deserialize, Deserializer};
use serde_json::Value;
use std::fmt;

/// Start of the only key of a number read with arbitrary precision.
const NUMBER_KEY: &str = "$serde_json::private";

/// A field as trimmed text; missing and empty values are the empty text.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Text(pub String);

impl Text {
    /// Read the text.
    ///
    /// Parameters: self - field.
    /// Returns: the trimmed text.
    pub fn get(&self) -> &str {
        self.0.trim()
    }

    /// Prefer this text over another one.
    ///
    /// Parameters: self - first choice; other - used when the first is empty.
    /// Returns: the first text that is not empty.
    pub fn or<'a>(&'a self, other: &'a Text) -> &'a str {
        if self.0.is_empty() { other.get() } else { self.get() }
    }
}

/// Reads any JSON value as text.
struct TextVisitor;

impl<'de> Visitor<'de> for TextVisitor {
    type Value = Text;

    /// Describe what is accepted.
    ///
    /// Parameters: self - visitor; out - destination.
    /// Returns: the write result.
    fn expecting(&self, out: &mut fmt::Formatter) -> fmt::Result {
        out.write_str("any value")
    }

    /// Read null as empty.
    ///
    /// Parameters: self - visitor.
    /// Returns: empty text.
    fn visit_unit<E>(self) -> Result<Text, E> {
        Ok(Text::default())
    }

    /// Read a truth value, where false is empty.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: its text.
    fn visit_bool<E>(self, value: bool) -> Result<Text, E> {
        Ok(Text(if value { "True".into() } else { String::new() }))
    }

    /// Read text.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: a copy.
    fn visit_str<E>(self, value: &str) -> Result<Text, E> {
        Ok(Text(value.to_owned()))
    }

    /// Read owned text.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: the same text.
    fn visit_string<E>(self, value: String) -> Result<Text, E> {
        Ok(Text(value))
    }

    /// Read a decoded number, where zero is empty.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: its text.
    fn visit_u64<E>(self, value: u64) -> Result<Text, E> {
        Ok(Text(if value == 0 { String::new() } else { value.to_string() }))
    }

    /// Read a decoded number, where zero is empty.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: its text.
    fn visit_i64<E>(self, value: i64) -> Result<Text, E> {
        Ok(Text(if value == 0 { String::new() } else { value.to_string() }))
    }

    /// Read a decoded number, where zero is empty.
    ///
    /// Parameters: self - visitor; value - input.
    /// Returns: its text.
    fn visit_f64<E>(self, value: f64) -> Result<Text, E> {
        Ok(Text(if value == 0.0 { String::new() } else { value.to_string() }))
    }

    /// Skip a list, which no text field holds.
    ///
    /// Parameters: self - visitor; list - input.
    /// Returns: empty text, or the reading error.
    fn visit_seq<A: SeqAccess<'de>>(self, mut list: A) -> Result<Text, A::Error> {
        while list.next_element::<IgnoredAny>()?.is_some() {}
        Ok(Text::default())
    }

    /// Read a number, where zero is empty, and skip any object.
    ///
    /// Parameters: self - visitor; map - input.
    /// Returns: the number's text, or the reading error.
    fn visit_map<A: MapAccess<'de>>(self, mut map: A) -> Result<Text, A::Error> {
        let mut result = Text::default();
        while let Some(key) = map.next_key::<String>()? {
            if key.starts_with(NUMBER_KEY) {
                let number = map.next_value::<String>()?;
                if number.parse::<f64>().is_ok_and(|value| value != 0.0) {
                    result = Text(number);
                }
            } else {
                map.next_value::<IgnoredAny>()?;
            }
        }
        Ok(result)
    }
}

impl<'de> Deserialize<'de> for Text {
    /// Read any value as text.
    ///
    /// Parameters: input - serialized value.
    /// Returns: the text, or the reading error.
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        input.deserialize_any(TextVisitor)
    }
}

/// The launch settings that tie a session to a note or a feature.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
struct LaunchFields {
    #[serde(rename = "KBW_IN_PROGRESS_NOTE_ID")]
    note_id: Text,
    #[serde(rename = "PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID")]
    old_note_id: Text,
    #[serde(rename = "KBW_NOTES_FILE")]
    notes_file: Text,
    #[serde(rename = "PHRASE_AUTOMATION_NOTES_FILE")]
    old_notes_file: Text,
    #[serde(rename = "ACC_FEATURE_KEY")]
    feature_key: Text,
    #[serde(rename = "PWD")]
    directory: Text,
    #[serde(rename = "OLDPWD")]
    old_directory: Text,
}

/// Launch settings, empty when the record holds something else.
#[derive(Clone, Debug, Default)]
struct LaunchEnv(LaunchFields);

/// Reads launch settings from an object only.
struct LaunchVisitor;

impl<'de> Visitor<'de> for LaunchVisitor {
    type Value = LaunchEnv;

    /// Describe what is accepted.
    ///
    /// Parameters: self - visitor; out - destination.
    /// Returns: the write result.
    fn expecting(&self, out: &mut fmt::Formatter) -> fmt::Result {
        out.write_str("launch settings")
    }

    /// Read the settings.
    ///
    /// Parameters: self - visitor; map - input.
    /// Returns: the known settings, or the reading error.
    fn visit_map<A: MapAccess<'de>>(self, map: A) -> Result<LaunchEnv, A::Error> {
        LaunchFields::deserialize(MapAccessDeserializer::new(map)).map(LaunchEnv)
    }

    /// Read a decoded number.
    ///
    /// Parameters: self - visitor; _value - input.
    /// Returns: no settings.
    fn visit_u64<E>(self, _value: u64) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read a decoded number.
    ///
    /// Parameters: self - visitor; _value - input.
    /// Returns: no settings.
    fn visit_i64<E>(self, _value: i64) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read a decoded number.
    ///
    /// Parameters: self - visitor; _value - input.
    /// Returns: no settings.
    fn visit_f64<E>(self, _value: f64) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read null as no settings.
    ///
    /// Parameters: self - visitor.
    /// Returns: no settings.
    fn visit_unit<E>(self) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read a truth value as no settings.
    ///
    /// Parameters: self - visitor; _value - ignored.
    /// Returns: no settings.
    fn visit_bool<E>(self, _value: bool) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read text as no settings.
    ///
    /// Parameters: self - visitor; _value - ignored.
    /// Returns: no settings.
    fn visit_str<E>(self, _value: &str) -> Result<LaunchEnv, E> {
        Ok(LaunchEnv::default())
    }

    /// Read a list as no settings.
    ///
    /// Parameters: self - visitor; list - input.
    /// Returns: no settings, or the reading error.
    fn visit_seq<A: SeqAccess<'de>>(self, mut list: A) -> Result<LaunchEnv, A::Error> {
        while list.next_element::<IgnoredAny>()?.is_some() {}
        Ok(LaunchEnv::default())
    }
}

impl<'de> Deserialize<'de> for LaunchEnv {
    /// Read launch settings from any value.
    ///
    /// Parameters: input - serialized value.
    /// Returns: the settings, or the reading error.
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        input.deserialize_any(LaunchVisitor)
    }
}

/// Read a launch command, which counts only when it is a list.
///
/// Parameters: input - serialized value.
/// Returns: the arguments, nothing for another type, or the reading error.
fn command<'de, D: Deserializer<'de>>(input: D) -> Result<Option<Vec<Text>>, D::Error> {
    let value = Value::deserialize(input)?;
    Ok(match value {
        Value::Array(parts) => Some(parts.into_iter().map(|part| Text::deserialize(part).unwrap_or_default()).collect()),
        _ => None,
    })
}

/// A tracked agent or a saved session. Both describe one agent run.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Row {
    pub id: Text,
    pub kind: Text,
    pub tmux_name: Text,
    pub token: Text,
    pub queue_id: Text,
    feature_key: Text,
    #[serde(rename = "phrase_automation_note_id")]
    agent_note_id: Text,
    pub cwd: Text,
    pub project_path: Text,
    pub project_name: Text,
    pub summary: Text,
    pub command: Text,
    pub task_description: Text,
    active_turn: Text,
    pub run_phase: Text,
    pub active_started_at: Text,
    pub started_at: Text,
    pub ended_at: Text,
    pub last_opened_at: Text,
    pub interrupted_at: Text,
    pub stopped_at: Text,
    pub native_interrupted_at: Text,
    #[serde(deserialize_with = "command")]
    pub launch_command: Option<Vec<Text>>,
    launch_env: LaunchEnv,
}

impl Row {
    /// Tell whether the agent is working on a turn.
    ///
    /// Parameters: self - agent.
    /// Returns: whether a turn is active.
    pub fn is_active(&self) -> bool {
        !self.active_turn.0.is_empty()
    }

    /// Find the note a tracked agent names.
    ///
    /// Parameters: self - agent.
    /// Returns: the note id, or empty text.
    pub fn agent_note(&self) -> &str {
        self.agent_note_id.get()
    }

    /// Find the feature a tracked agent names.
    ///
    /// Parameters: self - agent.
    /// Returns: the feature key, or empty text.
    pub fn agent_feature(&self) -> &str {
        self.feature_key.get()
    }

    /// Find the note a saved session was launched for.
    ///
    /// Parameters: self - session.
    /// Returns: the note id, or empty text.
    pub fn session_note(&self) -> &str {
        self.launch_env.0.note_id.or(&self.launch_env.0.old_note_id)
    }

    /// Find the notes file a saved session was launched from.
    ///
    /// Parameters: self - session.
    /// Returns: the path, or empty text.
    pub fn session_notes_file(&self) -> &str {
        self.launch_env.0.notes_file.or(&self.launch_env.0.old_notes_file)
    }

    /// Find the feature a saved session was launched for.
    ///
    /// Parameters: self - session.
    /// Returns: the feature key, or empty text.
    pub fn session_feature(&self) -> &str {
        self.launch_env.0.feature_key.get()
    }

    /// Find the directory a saved session was launched in.
    ///
    /// Parameters: self - session.
    /// Returns: the path, or empty text.
    pub fn session_directory(&self) -> &str {
        self.launch_env.0.directory.or(&self.launch_env.0.old_directory)
    }

    /// Name a saved session by its id, else by its terminal.
    ///
    /// Parameters: self - session.
    /// Returns: the name, or empty text.
    pub fn identity(&self) -> &str {
        self.id.or(&self.tmux_name)
    }
}

/// Read records from decoded JSON, leaving out values that are not records.
///
/// Parameters: values - decoded list.
/// Returns: one entry per value, with an empty record for an unusable one.
pub fn rows(values: Vec<Value>) -> Vec<Row> {
    trace!("row::rows: values={}", values.len());
    let result: Vec<Row> = values.into_iter().map(convert).collect();
    trace!("row::rows: result={}", result.len());
    result
}

/// Convert one decoded value, using the default for an unusable one.
///
/// Parameters: value - decoded JSON.
/// Returns: the typed value.
fn convert<T: DeserializeOwned + Default>(value: Value) -> T {
    serde_json::from_value(value).unwrap_or_default()
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    /// Odd field types read like Python's `str(value or "").strip()`.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_odd_types() {
        trace!("reads_odd_types: parameters=none");
        let found = rows(vec![
            json!({"id": 7, "kind": null, "active_turn": 0, "tmux_name": " acc-a ", "launch_env": 3, "launch_command": "x"}),
            json!({"id": 0, "active_turn": 1, "cwd": [1], "launch_env": {"PHRASE_AUTOMATION_IN_PROGRESS_NOTE_ID": "n", "X": {"y": 1}}}),
            json!("junk"),
        ]);
        assert_eq!((found[0].id.get(), found[0].kind.get(), found[0].tmux_name.get()), ("7", "", "acc-a"));
        assert!(!found[0].is_active() && found[0].launch_command.is_none());
        assert_eq!((found[1].id.get(), found[1].session_note(), found[1].cwd.get()), ("", "n", ""));
        assert!(found[1].is_active() && found[2].identity().is_empty());
        trace!("reads_odd_types: result=()");
    }
}
