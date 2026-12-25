//! Checks on the fields this revision owns. Unknown fields are never judged.

use super::{instant, text, Outcome, COLLECTIONS, FILTER_CATEGORIES};
use crate::trace;
use serde_json::{Map, Value};
use std::collections::HashSet;

const MAX_PROJECTS: usize = 50;
const MAX_TAGS: usize = 30;
const PRIORITIES: [&str; 3] = ["high", "medium", "low"];
const CHRONOTYPES: [&str; 3] = ["morning", "midday", "night"];
pub const EFFORTS: [&str; 6] = ["low", "medium", "high", "xhigh", "max", "ultra"];
const TILES: [&str; 4] = ["right", "left", "top", "bottom"];
const IMAGE_SUFFIXES: [&str; 5] = ["png", "jpg", "gif", "webp", "bmp"];
/// Fields every note must carry.
const REQUIRED: [&str; 20] = [
    "id", "text", "created_at", "deadline", "notify", "notified_at", "priority", "project",
    "event_date", "notify_before", "daily", "daily_done_at", "tags", "agent_harness",
    "agent_model", "agent_effort", "blocked_on", "schedule_duration", "schedule_started_at",
    "images",
];

type Fields = Map<String, Value>;
type Ids<'a> = HashSet<&'a str>;

/// Check a current-version document.
///
/// Parameters: document - the document to check.
/// Returns: unit, or the first problem found.
pub fn document(document: &Fields) -> Outcome<()> {
    trace!("validate::document: document=<private>");
    let projects = projects(document)?;
    presets(document)?;
    let tags = tags(document)?;
    groups(document, &projects)?;
    filters(document)?;
    workspaces(document)?;
    for name in COLLECTIONS {
        let notes = list(document, name)
            .ok_or_else(|| format!("notes JSON field '{name}' must be a list"))?;
        for value in notes {
            note(value, name, &projects, &tags)
                .map_err(|problem| format!("notes JSON field '{name}' {problem}"))?;
        }
    }
    trace!("validate::document: result=()");
    Ok(())
}

/// Look up a list field.
///
/// Parameters: fields - the owning object; name - field name.
/// Returns: its items, or nothing when absent or not a list.
fn list<'a>(fields: &'a Fields, name: &str) -> Option<&'a Vec<Value>> {
    fields.get(name).and_then(Value::as_array)
}

/// Collect the unique ids of named, optionally coloured records.
///
/// Parameters: values - the records; kind - singular name for messages; colored - whether a colour is required.
/// Returns: every id, or the first malformed record.
fn named<'a>(values: &'a [Value], kind: &str, colored: bool) -> Outcome<Ids<'a>> {
    trace!("validate::named: count={} kind={kind} colored={colored}", values.len());
    let mut ids = HashSet::new();
    for value in values {
        let text = |field| value.get(field).and_then(Value::as_str);
        let (Some(id), Some(_)) = (text("id"), text("name")) else {
            return Err(format!("notes JSON {kind} id and name must be strings"));
        };
        if colored && !is_color(value.get("color")) {
            return Err("project color must be three integers between 0 and 255".into());
        }
        if !ids.insert(id) {
            return Err(format!("notes JSON field '{kind}s' contains a duplicate id"));
        }
    }
    trace!("validate::named: result={}", ids.len());
    Ok(ids)
}

/// Report whether a value holds three colour channels.
///
/// Parameters: value - stored colour, when present.
/// Returns: whether it is a list of three integers from 0 through 255.
pub fn is_color(value: Option<&Value>) -> bool {
    trace!("validate::is_color: value={value:?}");
    let result = value.and_then(Value::as_array).is_some_and(|channels| {
        channels.len() == 3 && channels.iter().all(|channel| in_range(channel, 0, 255))
    });
    trace!("validate::is_color: result={result}");
    result
}

/// Report whether a value is an integer within bounds.
///
/// Parameters: value - stored value; low, high - inclusive bounds.
/// Returns: whether it qualifies; booleans and decimals never do.
pub fn in_range(value: &Value, low: i64, high: i64) -> bool {
    value.as_i64().is_some_and(|number| (low..=high).contains(&number))
}

/// Check the project catalogue.
///
/// Parameters: document - the document.
/// Returns: every project id, or the first problem.
fn projects(document: &Fields) -> Outcome<Ids<'_>> {
    trace!("validate::projects: document=<private>");
    let values = list(document, "projects")
        .filter(|values| values.len() <= MAX_PROJECTS)
        .ok_or_else(|| {
            format!("notes JSON field 'projects' must be a list of at most {MAX_PROJECTS} projects")
        })?;
    for value in values {
        if value.get("path").is_some_and(|path| !path.is_string()) {
            return Err("notes JSON project path must be a string".into());
        }
        if value.get("hidden").is_some_and(|hidden| !hidden.is_boolean()) {
            return Err("notes JSON project hidden must be a boolean".into());
        }
        if !optional(value.get("workspace"), |number| in_range(number, 1, 10)) {
            return Err("workspace must be an integer from 1 through 10".into());
        }
    }
    let result = named(values, "project", true)?;
    trace!("validate::projects: result={}", result.len());
    Ok(result)
}

/// Check the tag catalogue.
///
/// Parameters: document - the document.
/// Returns: every tag id, or the first problem.
fn tags(document: &Fields) -> Outcome<Ids<'_>> {
    trace!("validate::tags: document=<private>");
    let values = list(document, "tags").filter(|values| values.len() <= MAX_TAGS).ok_or_else(
        || format!("notes JSON field 'tags' must be a list of at most {MAX_TAGS} tags"),
    )?;
    let result = named(values, "tag", true)?;
    trace!("validate::tags: result={}", result.len());
    Ok(result)
}

/// Check project groups.
///
/// Parameters: document - the document; projects - known project ids.
/// Returns: unit, or the first problem.
fn groups(document: &Fields, projects: &Ids) -> Outcome<()> {
    trace!("validate::groups: document=<private> projects={}", projects.len());
    let values =
        list(document, "groups").ok_or("notes JSON field 'groups' must be a list")?;
    named(values, "group", false)?;
    for value in values {
        let members = value.get("project_ids").and_then(Value::as_array);
        if !members.is_some_and(|members| members.iter().all(|id| known(id, projects))) {
            return Err(
                "notes JSON field 'groups' references an unknown or malformed project".into()
            );
        }
    }
    trace!("validate::groups: result=()");
    Ok(())
}

/// Check saved agent launch presets.
///
/// Parameters: document - the document.
/// Returns: unit, or the first problem.
fn presets(document: &Fields) -> Outcome<()> {
    trace!("validate::presets: document=<private>");
    let values = list(document, "agent_presets")
        .ok_or("notes JSON field 'agent_presets' must be a list")?;
    let mut ids = HashSet::new();
    for value in values {
        let (Some(id), Some(harness), Some(model), Some(effort)) =
            (value.get("id"), value.get("harness"), value.get("model"), value.get("effort"))
        else {
            return Err("notes JSON field 'agent_presets' contains an invalid preset".into());
        };
        if !id.as_str().is_some_and(|id| ids.insert(id)) {
            return Err("notes JSON agent preset id must be a unique string".into());
        }
        if !harness.as_str().is_some_and(|harness| !harness.is_empty()) {
            return Err("agent preset harness must be a non-empty launcher string".into());
        }
        if !optional(Some(model), Value::is_string) {
            return Err("note agent model must be a model id string".into());
        }
        if !optional(Some(effort), |effort| one_of(effort, &EFFORTS)) {
            return Err(format!("unknown agent effort: {effort}"));
        }
    }
    trace!("validate::presets: result=()");
    Ok(())
}

/// Check the saved browse filters.
///
/// Parameters: document - the document.
/// Returns: unit, or the first problem.
fn filters(document: &Fields) -> Outcome<()> {
    trace!("validate::filters: document=<private>");
    let saved = document
        .get("browse_filters")
        .and_then(Value::as_object)
        .ok_or("notes JSON field 'browse_filters' must be an object")?;
    for name in FILTER_CATEGORIES {
        if !saved.get(name).is_some_and(|values| all_strings(values, |_| true)) {
            return Err(format!("notes JSON field 'browse_filters.{name}' must be a string list"));
        }
    }
    trace!("validate::filters: result=()");
    Ok(())
}

/// Check the settings kept per workspace.
///
/// Parameters: document - the document.
/// Returns: unit, or the first problem.
fn workspaces(document: &Fields) -> Outcome<()> {
    trace!("validate::workspaces: document=<private>");
    let mapping = |name: &str| -> Outcome<Vec<&Value>> {
        let Some(value) = document.get(name) else { return Ok(Vec::new()) };
        let fields = value
            .as_object()
            .ok_or_else(|| format!("notes JSON field '{name}' must be an object"))?;
        if !fields.keys().all(|key| !key.is_empty() && key.chars().all(char::is_numeric)) {
            return Err(format!("notes JSON field '{name}' keys must be workspace numbers"));
        }
        Ok(fields.values().collect())
    };
    if !mapping("workspace_filters")?.iter().all(|values| all_strings(values, |_| true)) {
        return Err(
            "notes JSON field 'workspace_filters' values must be lists of project ids".into()
        );
    }
    for value in mapping("workspace_placements")? {
        if !value.is_object() {
            return Err("notes JSON field 'workspace_placements' values must be objects".into());
        }
        if !optional(value.get("monitor"), |number| in_range(number, 1, 6)) {
            return Err("Monitor must be an integer from 1 through 6".into());
        }
        let tile = |value: &Value| {
            value.as_str().is_some_and(|tile| {
                TILES.contains(&text::strip(tile).to_lowercase().as_str())
            })
        };
        if !optional(value.get("tile"), tile) {
            return Err("tile must be one of: right, left, top, bottom".into());
        }
    }
    trace!("validate::workspaces: result=()");
    Ok(())
}

/// Check one note.
///
/// Parameters: value - the note; collection - where it is stored; projects, tags - known ids.
/// Returns: unit, or the problem worded to follow the collection name.
fn note(value: &Value, collection: &str, projects: &Ids, tags: &Ids) -> Outcome<()> {
    trace!("validate::note: value=<private> collection={collection}");
    let fields = value
        .as_object()
        .filter(|fields| REQUIRED.iter().all(|name| fields.contains_key(*name)))
        .ok_or("contains an invalid note")?;
    let get = |name: &str| fields.get(name);
    let set = |name: &str| fields.get(name).is_some_and(|value| !value.is_null());
    let filled = |text: &str| !text::strip(text).is_empty();
    let checks: [(&str, bool); 18] = [
        ("contains invalid text metadata",
            ["id", "text", "created_at"].iter().all(|name| fields[*name].is_string())),
        ("contains invalid notify state", fields["notify"].is_boolean()),
        ("contains invalid daily state", fields["daily"].is_boolean()),
        ("contains invalid agent_harness", optional(get("agent_harness"), Value::is_string)),
        ("contains invalid agent_model", optional(get("agent_model"), Value::is_string)),
        ("contains invalid agent_codex_instance", optional(get("agent_codex_instance"), is_positive)),
        ("contains invalid agent_task", optional(get("agent_task"), Value::is_string)),
        ("contains invalid agent_worktree", optional(get("agent_worktree"), Value::is_string)),
        ("contains invalid dispatch_skills",
            get("dispatch_skills").is_none_or(|skills| all_strings(skills, filled))),
        ("contains invalid system_tags",
            get("system_tags").is_none_or(|labels| all_strings(labels, filled))),
        ("contains invalid original_text", optional(get("original_text"), Value::is_string)),
        ("contains invalid chronotype",
            optional(get("chronotype"), |band| one_of(band, &CHRONOTYPES))),
        ("contains invalid agent_effort",
            optional(get("agent_effort"), |effort| one_of(effort, &EFFORTS))),
        ("contains invalid blocked_on", optional(get("blocked_on"), Value::is_string)),
        ("contains a chain link outside blocked_notes",
            collection == "blocked_notes" || !set("blocked_on")),
        ("contains invalid image attachments", all_strings(&fields["images"], is_image)),
        ("contains an invalid priority",
            optional(get("priority"), |priority| one_of(priority, &PRIORITIES))),
        ("references an unknown project", optional(get("project"), |id| known(id, projects))),
    ];
    if let Some((problem, _)) = checks.iter().find(|(_, passed)| !passed) {
        return Err((*problem).into());
    }
    if !fields["tags"].as_array().is_some_and(|labels| labels.iter().all(|id| known(id, tags))) {
        return Err("references an unknown or malformed tag".into());
    }
    schedule(fields)?;
    trace!("validate::note: result=()");
    Ok(())
}

/// Check the dates and durations of one note.
///
/// Parameters: fields - a note with every required field.
/// Returns: unit, or the problem worded to follow the collection name.
fn schedule(fields: &Fields) -> Outcome<()> {
    trace!("validate::schedule: fields=<private>");
    for name in ["schedule_duration", "notify_before"] {
        if !optional(fields.get(name), |value| value.as_str().is_some_and(is_duration)) {
            return Err(format!("contains invalid {name}"));
        }
    }
    if !optional(fields.get("schedule_started_at"), Value::is_string) {
        return Err("contains invalid schedule_started_at".into());
    }
    if !fields["blocked_on"].is_null() && !fields["schedule_started_at"].is_null() {
        return Err("contains a blocked schedule that is not frozen".into());
    }
    for name in ["created_at", "deadline", "notified_at", "event_date", "daily_done_at"] {
        match &fields[name] {
            Value::Null => (),
            Value::String(moment) => {
                instant::parse(moment).map_err(|error| format!("contains invalid {name}: {error}"))?;
            }
            _ => return Err(format!("contains invalid {name}")),
        }
    }
    if !fields["event_date"].is_null() && !fields["deadline"].is_null() {
        return Err("contains an event with a deadline".into());
    }
    trace!("validate::schedule: result=()");
    Ok(())
}

/// Accept an absent or null value, or test the value.
///
/// Parameters: value - stored value, when present; test - the requirement.
/// Returns: whether it is acceptable.
fn optional(value: Option<&Value>, test: impl Fn(&Value) -> bool) -> bool {
    value.is_none_or(|value| value.is_null() || test(value))
}

/// Report whether a value is one of some words.
///
/// Parameters: value - stored value; words - accepted words.
/// Returns: whether it matches.
fn one_of(value: &Value, words: &[&str]) -> bool {
    value.as_str().is_some_and(|word| words.contains(&word))
}

/// Report whether a value is an existing id.
///
/// Parameters: value - stored value; ids - known ids.
/// Returns: whether it is known.
fn known(value: &Value, ids: &Ids) -> bool {
    value.as_str().is_some_and(|id| ids.contains(id))
}

/// Report whether a value is a list of acceptable strings.
///
/// Parameters: value - stored value; test - requirement for each string.
/// Returns: whether every item qualifies.
fn all_strings(value: &Value, test: impl Fn(&str) -> bool) -> bool {
    value.as_array().is_some_and(|items| items.iter().all(|item| item.as_str().is_some_and(&test)))
}

/// Report whether a value is an integer above zero of any size.
///
/// Parameters: value - stored value.
/// Returns: whether it qualifies.
fn is_positive(value: &Value) -> bool {
    value.as_number().is_some_and(|number| {
        let digits = number.to_string();
        digits != "0" && digits.bytes().all(|byte| byte.is_ascii_digit())
    })
}

/// Report whether text is a private image attachment name, never a path.
///
/// Parameters: name - stored attachment name.
/// Returns: whether it is 32 characters and a known image ending.
fn is_image(name: &str) -> bool {
    name.rsplit_once('.').is_some_and(|(stem, suffix)| {
        !name.contains('/')
            && stem.chars().count() == 32
            && IMAGE_SUFFIXES.contains(&suffix.to_lowercase().as_str())
    })
}

/// Report whether text is a duration such as `00:15:00`.
///
/// Parameters: value - stored duration.
/// Returns: whether it has hours, minutes and seconds in range.
fn is_duration(value: &str) -> bool {
    let parts: Vec<&str> = value.split(':').collect();
    let digits = |part: &&str| !part.is_empty() && part.bytes().all(|byte| byte.is_ascii_digit());
    let below_sixty = |part: &&str| part.parse::<u64>().is_ok_and(|number| number < 60);
    parts.len() == 3 && parts.iter().all(digits) && parts[1..].iter().all(below_sixty)
}
