//! Fields every stored note carries, and changes to one note.

use super::Outcome;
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
pub fn complete(note: &mut Map<String, Value>) {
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

/// Move a finished note from In Progress to Done and release the notes waiting for it.
///
/// Parameters: document - every stored field; id - the note; kept - most finished notes to
///   keep; now - time at which released timers start.
/// Returns: unit, or why nothing was moved.
pub fn finish(document: &mut Map<String, Value>, id: &str, kept: Option<usize>, now: &str) -> Outcome<()> {
    trace!("entry::finish: document=<private> id={id} kept={kept:?} now={now}");
    let active = collection(document, "in_progress_notes")?;
    let found = active.iter().position(|note| text(note, "id") == Some(id));
    let mut moved = active.remove(found.ok_or("no in-progress note has this id")?);
    let note = moved.as_object_mut().ok_or("the note must be an object")?;
    complete(note);
    note.shift_remove("terminal_launch");
    release(note, now);
    note["notify"] = false.into();
    note["notified_at"] = Value::Null;

    let blocked = collection(document, "blocked_notes")?;
    let (mut released, waiting): (Vec<Value>, Vec<Value>) =
        std::mem::take(blocked).into_iter().partition(|note| text(note, "blocked_on") == Some(id));
    *blocked = waiting;
    released.iter_mut().filter_map(Value::as_object_mut).for_each(|note| release(note, now));
    collection(document, "current_notes")?.append(&mut released);

    let done = collection(document, "done_notes")?;
    done.push(moved);
    let surplus = kept.map_or(0, |kept| done.len().saturating_sub(kept));
    done.drain(..surplus);
    trace!("entry::finish: result=()");
    Ok(())
}

/// Find the stored notes of one collection.
///
/// Parameters: document - every stored field; name - collection name.
/// Returns: its notes, or an explanation when it is not a list.
fn collection<'a>(document: &'a mut Map<String, Value>, name: &str) -> Outcome<&'a mut Vec<Value>> {
    trace!("entry::collection: document=<private> name={name}");
    let result = document.get_mut(name).and_then(Value::as_array_mut);
    trace!("entry::collection: found={}", result.is_some());
    result.ok_or_else(|| format!("notes JSON field '{name}' must be a list"))
}

/// Read one text field of a note.
///
/// Parameters: note - the stored note; name - field name.
/// Returns: its text, or nothing when it is absent or not text.
fn text<'a>(note: &'a Value, name: &str) -> Option<&'a str> {
    trace!("entry::text: note=<private> name={name}");
    let result = note.get(name).and_then(Value::as_str);
    trace!("entry::text: found={}", result.is_some());
    result
}

/// Stop a note from waiting for another one and start its timer.
///
/// Parameters: note - the stored note; now - time at which its timer starts.
/// Returns: nothing.
fn release(note: &mut Map<String, Value>, now: &str) {
    trace!("entry::release: note=<private> now={now}");
    note.insert("blocked_on".into(), Value::Null);
    let timed = note.get("schedule_duration").and_then(Value::as_str).is_some_and(|value| !value.is_empty());
    if timed && note.get("schedule_started_at").is_none_or(Value::is_null) {
        note.insert("schedule_started_at".into(), now.into());
    }
    trace!("entry::release: result=()");
}
