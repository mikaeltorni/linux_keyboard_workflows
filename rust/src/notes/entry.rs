//! Fields every stored note carries, and changes to one note.

use crate::trace;
use serde_json::{json, Map, Value};

/// Internal tag showing that a note's work moved to another agent.
const TRANSFER_TAG: &str = "context-transfer";

/// The agent that takes over a note.
#[derive(Clone, Debug, PartialEq)]
pub struct Receiver {
    pub harness: String,
    pub model: Option<String>,
    pub effort: Option<String>,
    /// Codex account number; kept only for the `ca` launcher.
    pub instance: Option<serde_json::Number>,
    pub worktree: Option<String>,
}

/// List a new note's fields in the order the application writes them.
///
/// Parameters: none.
/// Returns: every field with its default value.
fn defaults() -> Map<String, Value> {
    trace!("entry::defaults: parameters=none");
    let fields = json!({
        "id": null, "text": null, "created_at": null, "deadline": null, "notify": true,
        "notified_at": null, "priority": null, "project": null, "event_date": null,
        "event_end": null, "recurrence": null, "recurrence_start": null, "recurrence_end": null,
        "notify_before": null, "tags": [], "system_tags": [], "daily": false,
        "daily_done_at": null, "agent_harness": null, "agent_model": null, "agent_effort": null,
        "agent_codex_instance": null, "agent_task": null, "night_mode": false,
        "cannot_one_agent": false, "dispatch_skills": [], "pinned": false, "benched": false,
        "agent_worktree": null, "watched_acc_session_id": "", "watched_acc_tmux_name": "",
        "watched_acc_session_name": "", "watched_acc_key": "", "agent_transferred": false,
        "blocked_on": null, "schedule_duration": null, "schedule_started_at": null, "images": [],
        "original_text": null, "edited_at": null, "chronotype": null
    });
    let Value::Object(result) = fields else { unreachable!("the literal is an object") };
    trace!("entry::defaults: count={}", result.len());
    result
}

/// Remove the name of the AI task from a note.
///
/// Parameters: note - the stored note.
/// Returns: nothing.
pub fn clear_task(note: &mut Map<String, Value>) {
    trace!("entry::clear_task: note=<private>");
    complete(note);
    note["agent_task"] = Value::Null;
    trace!("entry::clear_task: result=()");
}

/// Add the fields a note written by an older version lacks.
///
/// Parameters: note - the stored note.
/// Returns: nothing.
fn complete(note: &mut Map<String, Value>) {
    trace!("entry::complete: note=<private>");
    for (name, value) in defaults() {
        note.entry(name).or_insert(value);
    }
    trace!("entry::complete: result=()");
}

/// Record that a note's work moved to another agent.
///
/// Fields written by newer versions are kept.
///
/// Parameters: note - the stored note; receiver - its new agent, or nothing to keep the old one.
/// Returns: nothing.
pub fn mark_transferred(note: &mut Map<String, Value>, receiver: Option<&Receiver>) {
    trace!("entry::mark_transferred: note=<private> receiver={receiver:?}");
    complete(note);
    if let Some(tags) = note["system_tags"].as_array_mut() {
        tags.retain(|tag| tag.as_str().is_none_or(|tag| tag.to_lowercase() != TRANSFER_TAG));
        tags.push(TRANSFER_TAG.into());
    }
    note["agent_transferred"] = true.into();
    if let Some(receiver) = receiver {
        note["agent_harness"] = receiver.harness.clone().into();
        note["agent_model"] = receiver.model.clone().into();
        note["agent_effort"] = receiver.effort.clone().into();
        note["agent_codex_instance"] = receiver.instance.clone().map_or(Value::Null, Value::Number);
        note["agent_worktree"] = receiver.worktree.clone().into();
    }
    trace!("entry::mark_transferred: result=()");
}
