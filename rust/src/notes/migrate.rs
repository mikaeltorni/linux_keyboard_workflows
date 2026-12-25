//! Upgrades of older documents, one schema version at a time.
//!
//! Every step edits the document in place, so fields it does not mention
//! survive.

use super::{instant, text, Outcome, COLLECTIONS, FILTER_CATEGORIES, SCHEMA_VERSION};
use crate::trace;
use serde_json::{json, Map, Value};
use std::io::Read;

type Document = Map<String, Value>;

/// Upgrade a document to the current schema.
///
/// Parameters: document - parsed document of any version.
/// Returns: whether anything changed, or why the document cannot be upgraded.
pub fn upgrade(document: &mut Document) -> Outcome<bool> {
    trace!("migrate::upgrade: document=<private>");
    let version = document.get("version").and_then(Value::as_i64).unwrap_or(SCHEMA_VERSION);
    if !(1..SCHEMA_VERSION).contains(&version) {
        // A missing or unknown version is opaque metadata, not an error.
        trace!("migrate::upgrade: result=false");
        return Ok(false);
    }
    if version == 1 {
        from_strings(document)?;
    } else {
        for step in version..SCHEMA_VERSION {
            upgrade_from(document, step)?;
        }
    }
    document.insert("version".into(), json!(SCHEMA_VERSION));
    trace!("migrate::upgrade: result=true");
    Ok(true)
}

/// Build a document from the two legacy text lists.
///
/// Parameters: current - active note texts; used - archived note texts.
/// Returns: a current-version document, or why no identifier could be made.
pub fn from_texts(current: &[String], used: &[String]) -> Outcome<Document> {
    trace!("migrate::from_texts: current={} used={}", current.len(), used.len());
    let base = instant::now();
    let entries = |texts: &[String], offset: usize| -> Outcome<Value> {
        let build = |(index, text): (usize, &String)| new_note(text, base + (offset + index) as i64);
        Ok(Value::Array(texts.iter().enumerate().map(build).collect::<Outcome<_>>()?))
    };
    let mut document = Map::new();
    document.insert("version".into(), json!(SCHEMA_VERSION));
    for name in COLLECTIONS {
        let notes = match name {
            "current_notes" => entries(current, 0)?,
            "used_notes" => entries(used, current.len())?,
            _ => json!([]),
        };
        document.insert(name.into(), notes);
    }
    for name in ["projects", "tags", "groups"] {
        document.insert(name.into(), json!([]));
    }
    document.insert("browse_filters".into(), empty_filters());
    document.insert("workspace_filters".into(), json!({}));
    document.insert("workspace_placements".into(), json!({}));
    document.insert("agent_presets".into(), json!([]));
    trace!("migrate::from_texts: document=<private>");
    Ok(document)
}

/// Build a note holding every field this revision owns.
///
/// Parameters: text - note text; created - creation moment in UTC microseconds.
/// Returns: the note, or why no identifier could be made.
pub fn new_note(text: &str, created: i64) -> Outcome<Value> {
    trace!("migrate::new_note: text=<private> created={created}");
    let id = random_id().map_err(|error| format!("cannot create a note id: {error}"))?;
    let result = json!({
        "id": id, "text": text, "created_at": instant::format_utc(created),
        "deadline": null, "notify": true, "notified_at": null, "priority": null,
        "project": null, "event_date": null, "event_end": null, "recurrence": null,
        "recurrence_start": null, "recurrence_end": null, "notify_before": null,
        "tags": [], "system_tags": [], "daily": false, "daily_done_at": null,
        "agent_harness": null, "agent_model": null, "agent_effort": null,
        "agent_codex_instance": null, "agent_task": null, "night_mode": false,
        "cannot_one_agent": false, "dispatch_skills": [], "pinned": false, "benched": false,
        "agent_worktree": null, "watched_acc_session_id": "", "watched_acc_tmux_name": "",
        "watched_acc_session_name": "", "watched_acc_key": "", "agent_transferred": false,
        "blocked_on": null, "schedule_duration": null, "schedule_started_at": null,
        "images": [], "original_text": null, "edited_at": null, "chronotype": null
    });
    trace!("migrate::new_note: result=<private>");
    Ok(result)
}

/// Create a random version 4 UUID.
///
/// Parameters: none.
/// Returns: its text form, or why the system gave no randomness.
fn random_id() -> std::io::Result<String> {
    trace!("migrate::random_id: parameters=none");
    let mut bytes = [0_u8; 16];
    std::fs::File::open("/dev/urandom")?.read_exact(&mut bytes)?;
    bytes[6] = bytes[6] & 0x0f | 0x40;
    bytes[8] = bytes[8] & 0x3f | 0x80;
    let mut result = String::new();
    for (index, byte) in bytes.iter().enumerate() {
        if matches!(index, 4 | 6 | 8 | 10) {
            result.push('-');
        }
        result.push_str(&format!("{byte:02x}"));
    }
    trace!("migrate::random_id: result={result}");
    Ok(result)
}

/// Describe a browse filter that hides nothing.
///
/// Parameters: none.
/// Returns: an empty list per dimension.
fn empty_filters() -> Value {
    trace!("migrate::empty_filters: parameters=none");
    let result = Value::Object(
        FILTER_CATEGORIES.iter().map(|name| ((*name).to_owned(), json!([]))).collect(),
    );
    trace!("migrate::empty_filters: result={result}");
    result
}

/// Convert version 1, which stored plain strings.
///
/// Parameters: document - version 1 document.
/// Returns: unit, or which list was malformed.
fn from_strings(document: &mut Document) -> Outcome<()> {
    trace!("migrate::from_strings: document=<private>");
    let texts = |name: &str| -> Outcome<Vec<String>> {
        let strings = document.get(name).and_then(Value::as_array).and_then(|values| {
            values.iter().map(|value| value.as_str().map(String::from)).collect()
        });
        strings.ok_or_else(|| format!("notes JSON field '{name}' must be a list of strings"))
    };
    let upgraded = from_texts(&texts("current_notes")?, &texts("used_notes")?)?;
    document.extend(upgraded);
    trace!("migrate::from_strings: result=()");
    Ok(())
}

/// Apply the single upgrade that follows one version.
///
/// Parameters: document - document of that version; version - its schema version.
/// Returns: unit, or which field was malformed.
fn upgrade_from(document: &mut Document, version: i64) -> Outcome<()> {
    trace!("migrate::upgrade_from: document=<private> version={version}");
    let early = ["current_notes", "used_notes"];
    let middle = ["current_notes", "used_notes", "done_notes"];
    match version {
        2 => each_note(document, &early, |note| default(note, "priority", Value::Null))?,
        3 => {
            each_note(document, &early, |note| default(note, "project", Value::Null))?;
            default_list(document, "projects")?;
        }
        4 => {
            each_note(document, &early, |_| ())?;
            default_list(document, "done_notes")?;
        }
        5 => {
            each_optional(document, |note| {
                let daily = note.get("daily").is_some_and(truthy);
                note.insert("daily".into(), json!(daily));
                default(note, "daily_done_at", Value::Null);
            })?;
            default(document, "projects", json!([]));
        }
        6 => {
            each_optional(document, |note| {
                if !note.get("tags").is_some_and(Value::is_array) {
                    note.insert("tags".into(), json!([]));
                }
            })?;
            default(document, "projects", json!([]));
            default(document, "tags", json!([]));
        }
        7 => {
            each_note(document, &middle, |note| default(note, "event_date", Value::Null))?;
            default(document, "projects", json!([]));
            default(document, "tags", json!([]));
        }
        8 => {
            each_note(document, &middle, |_| ())?;
            default_list(document, "in_progress_notes")?;
        }
        9 => {
            each_optional(document, |note| {
                default(note, "notify_before", Value::Null);
                if !note.get("event_date").is_none_or(Value::is_null) {
                    note.insert("deadline".into(), Value::Null);
                }
            })?;
            for name in ["projects", "tags", "groups"] {
                default(document, name, json!([]));
            }
        }
        10 => default_list(document, "groups")?,
        11 => {
            each_optional(document, |note| {
                for name in ["agent_harness", "agent_model", "agent_effort"] {
                    default(note, name, Value::Null);
                }
            })?;
            for name in ["projects", "tags", "groups"] {
                default(document, name, json!([]));
            }
        }
        12 => {
            each_optional(document, |_| ())?;
            for name in ["projects", "tags", "groups"] {
                default(document, name, json!([]));
            }
        }
        14 => drop(document.insert("browse_filters".into(), empty_filters())),
        15 => each_optional(document, |note| default(note, "blocked_on", Value::Null))?,
        16 => default_list(document, "agent_presets")?,
        17 => {
            // Version 19 introduced scheduled notes; any found here are already newer.
            let names = COLLECTIONS.map(|name| if name == "scheduled_notes" { "used_notes" } else { name });
            for name in names {
                default(document, name, json!([]));
            }
            each_note(document, &names, |note| {
                note.insert("schedule_duration".into(), Value::Null);
                note.insert("schedule_started_at".into(), Value::Null);
            })?;
        }
        18 => each_optional(document, |_| ())?,
        19 => each_optional(document, |note| drop(note.insert("images".into(), json!([]))))?,
        20 => drop(document.insert("workspace_filters".into(), json!({}))),
        21 => drop(document.insert("workspace_placements".into(), json!({}))),
        22 => each_optional(document, |note| {
            let renamed = match note.get("chronotype").and_then(Value::as_str) {
                Some("afternoon") => "midday",
                Some("evening") => "night",
                _ => return,
            };
            note.insert("chronotype".into(), json!(renamed));
        })?,
        // Version 13 added `hidden`, which is optional on every project.
        _ => (),
    }
    trace!("migrate::upgrade_from: result=()");
    Ok(())
}

/// Report whether Python would treat a stored value as true.
///
/// Parameters: value - any JSON value.
/// Returns: its truth value.
pub(super) fn truthy(value: &Value) -> bool {
    trace!("migrate::truthy: value=<private>");
    let result = match value {
        Value::Null => false,
        Value::Bool(flag) => *flag,
        Value::Number(number) => number.as_f64() != Some(0.0),
        Value::String(text) => !text.is_empty(),
        Value::Array(items) => !items.is_empty(),
        Value::Object(fields) => !fields.is_empty(),
    };
    trace!("migrate::truthy: result={result}");
    result
}

/// Add a field only when it is absent.
///
/// Parameters: fields - document or note; name - field; value - its default.
/// Returns: unit.
fn default(fields: &mut Document, name: &str, value: Value) {
    if !fields.contains_key(name) {
        fields.insert(name.into(), value);
    }
}

/// Add an empty list when absent and reject anything that is not a list.
///
/// Parameters: document - the document; name - its list field.
/// Returns: unit, or which field was malformed.
fn default_list(document: &mut Document, name: &str) -> Outcome<()> {
    trace!("migrate::default_list: document=<private> name={name}");
    default(document, name, json!([]));
    if !document[name].is_array() {
        return Err(format!("notes JSON field '{name}' must be a list"));
    }
    trace!("migrate::default_list: result=()");
    Ok(())
}

/// Change every note of all collections, creating missing collections.
///
/// Parameters: document - the document; change - edit applied to one note.
/// Returns: unit, or which collection was malformed.
fn each_optional(document: &mut Document, change: impl Fn(&mut Document)) -> Outcome<()> {
    trace!("migrate::each_optional: document=<private>");
    for name in COLLECTIONS {
        default(document, name, json!([]));
    }
    each_note(document, &COLLECTIONS, change)?;
    trace!("migrate::each_optional: result=()");
    Ok(())
}

/// Change every note of some collections.
///
/// Parameters: document - the document; names - required collections; change - edit applied to one note.
/// Returns: unit, or which collection was malformed.
fn each_note(document: &mut Document, names: &[&str], change: impl Fn(&mut Document)) -> Outcome<()> {
    trace!("migrate::each_note: document=<private> names={names:?}");
    for name in names {
        let malformed = || format!("notes JSON field '{name}' must be a list of notes");
        let notes = document.get_mut(*name).and_then(Value::as_array_mut).ok_or_else(malformed)?;
        for note in notes {
            change(note.as_object_mut().ok_or_else(malformed)?);
        }
    }
    trace!("migrate::each_note: result=()");
    Ok(())
}

/// Read the legacy text files that preceded the JSON document.
///
/// Parameters: current - active notes file; used - archived notes file.
/// Returns: a current-version document, or which file was unreadable.
pub fn from_legacy_files(
    current: Option<&std::path::Path>,
    used: Option<&std::path::Path>,
) -> Outcome<Document> {
    trace!("migrate::from_legacy_files: current={current:?} used={used:?}");
    let lines = |path: Option<&std::path::Path>| -> Outcome<Vec<String>> {
        let Some(path) = path else { return Ok(Vec::new()) };
        match std::fs::read_to_string(path) {
            Ok(raw) => Ok(text::note_lines(&raw)),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(Vec::new()),
            Err(error) => Err(format!("cannot read {}: {error}", path.display())),
        }
    };
    let result = from_texts(&lines(current)?, &lines(used)?);
    trace!("migrate::from_legacy_files: result=<private>");
    result
}
