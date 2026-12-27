//! Produce a patch for one selected note without round-tripping its private contents.
use super::Outcome;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};

#[derive(Deserialize)]
#[serde(tag = "action", rename_all = "snake_case")]
enum Edit {
    Schedule {
        value: Option<String>,
        now: String,
        blocked: bool,
    },
    Deadline {
        value: Option<String>,
        dated: bool,
    },
    NotifyBefore {
        value: Option<String>,
    },
    EventDate {
        value: Option<String>,
    },
    Recurrence {
        value: Option<String>,
        dated: bool,
    },
    RecurrenceWindow {
        start: Option<String>,
        end: Option<String>,
        repeating: bool,
    },
    EventEnd {
        value: Option<String>,
        dated: bool,
    },
    Notification {
        enabled: bool,
    },
    Pin {
        enabled: bool,
    },
    Bench {
        enabled: bool,
    },
    NightMode {
        enabled: bool,
    },
    CannotOneAgent {
        enabled: bool,
    },
}

/// Remove both date bounds whenever the repeat rule disappears.
/// Parameters: rule - normalized recurrence, absent when cleared.
/// Returns: replacement fields for the rule and any obsolete bounds.
fn recurrence(rule: Option<String>) -> Value {
    trace!("rule={rule:?}");
    let result = match rule {
        Some(value) => json!({"recurrence": value}),
        None => json!({"recurrence":null, "recurrence_start":null, "recurrence_end":null}),
    };
    trace!("result={result}");
    result
}

/// Apply the relationship between event dates, deadlines, spans and repetitions.
/// Parameters: date - new normalized event date or None to clear.
/// Returns: fields to replace on the selected row.
fn event_date(date: Option<String>) -> Value {
    trace!("date={date:?}");
    let mut result = if date.is_none() {
        let mut cleared = recurrence(None);
        cleared["event_end"] = Value::Null;
        cleared
    } else {
        json!({})
    };
    result["event_date"] = json!(date);
    result["deadline"] = Value::Null;
    trace!("result={result}");
    result
}

/// Calculate field changes after the store has selected and locked the row.
/// Parameters: edit - typed edit and the current metadata relevant to it.
/// Returns: changed fields, or null when an event prevents a deadline edit.
fn patch(edit: Edit) -> Value {
    trace!("edit=<note metadata>");
    let result = match edit {
        Edit::Schedule {
            value,
            now,
            blocked,
        } => {
            let started = (value.is_some() && !blocked).then_some(now);
            json!({"schedule_duration":value,"schedule_started_at":started})
        }
        Edit::Deadline { dated: true, .. } => Value::Null,
        Edit::Deadline { value, .. } => json!({"deadline":value,"notified_at":null}),
        Edit::NotifyBefore {
            value: Some(offset),
        } => json!({"notify_before":offset,"notify":true,"notified_at":null}),
        Edit::NotifyBefore { value: None } => json!({"notify_before":null,"notified_at":null}),
        Edit::EventDate { value } => event_date(value),
        Edit::Recurrence { value, dated } => recurrence(value.filter(|_| dated)),
        Edit::RecurrenceWindow {
            start,
            end,
            repeating,
        } => json!({
            "recurrence_start":start.filter(|_| repeating),
            "recurrence_end":end.filter(|_| repeating),
        }),
        Edit::EventEnd { value, dated } => json!({"event_end":value.filter(|_| dated)}),
        Edit::Notification { enabled: true } => json!({"notify":false}),
        Edit::Notification { enabled: false } => json!({"notify":true,"notified_at":null}),
        Edit::Pin { enabled } => json!({"pinned":!enabled}),
        Edit::Bench { enabled } => json!({"benched":!enabled}),
        Edit::NightMode { enabled } => json!({"night_mode":!enabled}),
        Edit::CannotOneAgent { enabled } => json!({"cannot_one_agent":!enabled}),
    };
    trace!("result={result}");
    result
}

/// Decode a note mutation from the service bridge.
/// Parameters: arguments - operation and normalized field values.
/// Returns: the selected patch, or an invalid request error.
pub fn answer(arguments: Value) -> Outcome<Value> {
    trace!("arguments=<note metadata>");
    let edit = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let result = patch(edit);
    trace!("result={result}");
    Ok(result)
}
