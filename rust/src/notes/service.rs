//! Operations for a Python NotesStore that already owns the document lock.
use super::{store::Store, validate, Outcome};
use crate::trace;
use serde::Deserialize;
use serde_json::Value;
use std::path::PathBuf;

#[derive(Deserialize)]
struct Source {
    path: PathBuf,
    legacy_current: Option<PathBuf>,
    legacy_used: Option<PathBuf>,
}

/// Load the shared document before applying the service's project catalogue.
/// Parameters: arguments - notes path and optional legacy text paths.
/// Returns: validated fields including any unrecognized metadata.
pub fn load(arguments: Value) -> Outcome<Value> {
    trace!("service::load: arguments=<paths>");
    let source: Source = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let store = Store {
        path: source.path,
        legacy_current: source.legacy_current,
        legacy_used: source.legacy_used,
        registry: None,
    };
    let fields = store.load_fields()?;
    trace!("service::load: result=<private>");
    Ok(Value::Object(fields))
}

/// Check service edits before either project or notes storage is changed.
/// Parameters: arguments - document awaiting persistence.
/// Returns: null after validation or the first malformed field.
pub fn check(arguments: Value) -> Outcome<Value> {
    trace!("service::check: arguments=<private>");
    checked_fields(&arguments)?;
    trace!("service::check: result=null");
    Ok(Value::Null)
}

/// Validate fields before either storage operation.
/// Parameters: arguments - service request with private notes.
/// Returns: validated fields borrowed from the request.
fn checked_fields(arguments: &Value) -> Outcome<&serde_json::Map<String, Value>> {
    trace!("service::checked_fields: arguments=<private>");
    let fields = arguments["document"]
        .as_object()
        .ok_or("notes JSON document must be an object")?;
    validate::document(fields)?;
    trace!("service::checked_fields: result=<private>");
    Ok(fields)
}

/// Atomically publish the final fields after the catalogue merge.
/// Parameters: arguments - destination path and merged document.
/// Returns: null after the replacement succeeds.
pub fn save(arguments: Value) -> Outcome<Value> {
    trace!("service::save: arguments=<private>");
    let fields = checked_fields(&arguments)?;
    let path = arguments["path"].as_str().ok_or("missing notes path")?;
    super::file::replace(std::path::Path::new(path), ".tmp", fields)?;
    trace!("service::save: result=null");
    Ok(Value::Null)
}
