//! Additive merge of one notes document into another.

use super::{migrate, COLLECTIONS};
use crate::trace;
use serde_json::{Map, Value};
use std::collections::HashSet;

type Fields = Map<String, Value>;

/// Lists whose entries are matched by id or name.
const CATALOGUES: [&str; 3] = ["projects", "tags", "groups"];
/// Note fields filled from the source when the target left them empty.
const METADATA: [&str; 8] = [
    "created_at",
    "deadline",
    "event_date",
    "notify_before",
    "notify",
    "notified_at",
    "priority",
    "project",
];

/// Add everything the target lacks, keeping every value it already has.
///
/// A note that exists in any collection stays there, so finished work is not brought back.
///
/// Parameters: target - document to extend; source - document to add from.
/// Returns: whether the target changed.
pub fn documents(target: &mut Fields, source: &Fields) -> bool {
    trace!("merge::documents: target=<private> source=<private>");
    let mut changed = false;
    for (key, value) in source {
        let handled = COLLECTIONS.contains(&key.as_str()) || CATALOGUES.contains(&key.as_str());
        if !handled && key != "version" {
            changed |= field(target, key, value);
        }
    }
    for collection in COLLECTIONS {
        for note in list(source, collection).iter().filter_map(Value::as_object) {
            changed |= add_note(target, collection, note);
        }
    }
    for name in CATALOGUES {
        for item in list(source, name) {
            if !list(target, name).iter().any(|known| same_item(known, item)) {
                push(target, name, item.clone());
                changed = true;
            }
        }
    }
    trace!("merge::documents: changed={changed}");
    changed
}

/// Look up a list.
///
/// Parameters: fields - the owning document; name - field name.
/// Returns: its items, or nothing when absent or not a list.
fn list<'a>(fields: &'a Fields, name: &str) -> &'a [Value] {
    trace!("merge::list: fields=<private> name={name}");
    let result = fields.get(name).and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
    trace!("merge::list: length={}", result.len());
    result
}

/// Append to a list, creating it when missing.
///
/// Parameters: fields - the owning document; name - field name; item - value to append.
/// Returns: nothing.
fn push(fields: &mut Fields, name: &str, item: Value) {
    trace!("merge::push: fields=<private> name={name} item=<private>");
    let slot = fields.entry(name).or_insert_with(|| Value::Array(Vec::new()));
    if let Some(items) = slot.as_array_mut() {
        items.push(item);
    }
    trace!("merge::push: result=()");
}

/// Complete a matching note wherever it is stored, or append a new one.
///
/// Parameters: target - document to extend; collection - the note's list; note - the source note.
/// Returns: whether the target changed.
fn add_note(target: &mut Fields, collection: &str, note: &Fields) -> bool {
    trace!("merge::add_note: target=<private> collection={collection} note=<private>");
    let known = COLLECTIONS.iter().find_map(|name| {
        let index = list(target, name)
            .iter()
            .position(|item| item.as_object().is_some_and(|item| same_note(item, note)))?;
        Some((*name, index))
    });
    let changed = match known {
        Some((name, index)) => {
            target[name][index].as_object_mut().is_some_and(|item| complete(item, note))
        }
        None => {
            push(target, collection, Value::Object(note.clone()));
            true
        }
    };
    trace!("merge::add_note: changed={changed}");
    changed
}

/// Fill the gaps of a note.
///
/// Parameters: target - note to complete; source - the same note elsewhere.
/// Returns: whether the target changed.
fn complete(target: &mut Fields, source: &Fields) -> bool {
    trace!("merge::complete: target=<private> source=<private>");
    let mut changed = false;
    for (key, value) in source {
        let fillable = METADATA.contains(&key.as_str()) && !empty(Some(value)) && empty(target.get(key));
        if fillable || !target.contains_key(key) {
            target.insert(key.clone(), value.clone());
            changed = true;
        }
    }
    trace!("merge::complete: changed={changed}");
    changed
}

/// Report whether a field holds nothing useful.
///
/// Parameters: value - stored value, when present.
/// Returns: whether it is missing, null or an empty string.
fn empty(value: Option<&Value>) -> bool {
    trace!("merge::empty: value=<private>");
    let result = value.is_none_or(|value| value.is_null() || value == "");
    trace!("merge::empty: result={result}");
    result
}

/// Read a field that can identify an entry.
///
/// Parameters: fields - note or catalogue entry; name - field name.
/// Returns: its value, or nothing when missing or blank.
fn identity<'a>(fields: &'a Fields, name: &str) -> Option<&'a Value> {
    trace!("merge::identity: fields=<private> name={name}");
    let result = fields.get(name).filter(|value| migrate::truthy(value));
    trace!("merge::identity: present={}", result.is_some());
    result
}

/// Report whether two entries are the same note.
///
/// Parameters: left, right - the notes.
/// Returns: whether their ids match, or their texts when either has no id.
fn same_note(left: &Fields, right: &Fields) -> bool {
    trace!("merge::same_note: left=<private> right=<private>");
    let result = match (identity(left, "id"), identity(right, "id")) {
        (Some(left), Some(right)) => left == right,
        _ => left.get("text") == right.get("text"),
    };
    trace!("merge::same_note: result={result}");
    result
}

/// Report whether two entries are the same project, tag or group.
///
/// Parameters: left, right - the entries.
/// Returns: whether an id or name matches, or both are equal.
fn same_item(left: &Value, right: &Value) -> bool {
    trace!("merge::same_item: left=<private> right=<private>");
    let shared = |name| match (left.as_object(), right.as_object()) {
        (Some(left), Some(right)) => identity(left, name).is_some() && identity(left, name) == identity(right, name),
        _ => false,
    };
    let result = shared("id") || shared("name") || left == right;
    trace!("merge::same_item: result={result}");
    result
}

/// Add one field, or the parts of it the target lacks.
///
/// Parameters: target - owning object; key - field name; value - the source value.
/// Returns: whether the target changed.
fn field(target: &mut Fields, key: &str, value: &Value) -> bool {
    trace!("merge::field: target=<private> key={key} value=<private>");
    let changed = match (target.get_mut(key), value) {
        (None, _) => {
            target.insert(key.to_owned(), value.clone());
            true
        }
        (Some(Value::Object(known)), Value::Object(added)) => {
            added.iter().fold(false, |changed, (key, value)| field(known, key, value) | changed)
        }
        (Some(Value::Array(known)), Value::Array(added)) => {
            let mut keys: HashSet<String> = known.iter().map(sorted).collect();
            let before = known.len();
            known.extend(added.iter().filter(|item| keys.insert(sorted(item))).cloned());
            known.len() > before
        }
        _ => false,
    };
    trace!("merge::field: changed={changed}");
    changed
}

/// Describe a value independently of its key order.
///
/// Parameters: value - any JSON value.
/// Returns: comparable text.
fn sorted(value: &Value) -> String {
    trace!("merge::sorted: value=<private>");
    let result = match value {
        Value::Object(fields) => {
            let mut parts: Vec<String> =
                fields.iter().map(|(key, value)| format!("{key:?}:{}", sorted(value))).collect();
            parts.sort();
            format!("{{{}}}", parts.join(","))
        }
        Value::Array(items) => {
            format!("[{}]", items.iter().map(sorted).collect::<Vec<_>>().join(","))
        }
        _ => value.to_string(),
    };
    trace!("merge::sorted: result=<private>");
    result
}
