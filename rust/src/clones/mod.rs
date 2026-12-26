//! Lists the GitHub repositories of an owner and clones the chosen ones.
pub mod cache;
pub mod local;
pub mod names;
pub mod owners;
pub mod remote;
pub mod run;

use crate::notes::file;
use crate::trace;
use serde_json::{Map, Value};
use std::path::Path;

/// Read a settings file of the clone menu.
///
/// Parameters: path - JSON file.
/// Returns: its contents; empty when it is missing or damaged.
fn document(path: &Path) -> Map<String, Value> {
    trace!("clones::document: path={}", path.display());
    let result = match file::read(path) {
        Ok(Some(value)) => value.as_object().cloned().unwrap_or_default(),
        _ => Map::new(),
    };
    trace!("clones::document: length={}", result.len());
    result
}
