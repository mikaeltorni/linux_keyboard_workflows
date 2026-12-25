//! Choice of the project a note belongs to.

use crate::notes::{paths, storage, text, Outcome};
use crate::trace;
use serde_json::{Map, Value};
use std::path::Path;

/// Find a project by its id, name or repository path.
///
/// Parameters: document - every stored field; selector - text from the command line.
/// Returns: the project's id, nothing for a blank selector, or that no project matches.
pub fn resolve(document: &Map<String, Value>, selector: &str) -> Outcome<Option<String>> {
    trace!("project::resolve: document=<private> selector={selector}");
    let wanted = text::strip(selector);
    if wanted.is_empty() {
        return Ok(None);
    }
    let projects = document.get("projects").and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
    let folded = caseless::default_case_fold_str(wanted);
    let named: Vec<&Value> = projects
        .iter()
        .filter(|project| {
            field(project, "id") == wanted || caseless::default_case_fold_str(field(project, "name")) == folded
        })
        .collect();
    let found = match named[..] {
        [project] => Some(project),
        _ => at_path(projects, wanted)?,
    };
    let result = found.map(|project| field(project, "id").to_owned());
    trace!("project::resolve: result={result:?}");
    result.map(Some).ok_or_else(|| format!("unknown notes project: {wanted}"))
}

/// Find the project whose repository contains a checkout.
///
/// Parameters: projects - stored projects; path - the checkout or one of its worktrees.
/// Returns: the first match, if any, or why the path is unusable.
pub fn at_path<'a>(projects: &'a [Value], path: &str) -> Outcome<Option<&'a Value>> {
    trace!("project::at_path: projects={} path={path}", projects.len());
    let wanted = paths::physical(Path::new(path))?;
    let repository = storage::main_checkout(&wanted);
    let mut result = None;
    for project in projects.iter().filter(|project| !field(project, "path").is_empty()) {
        let candidate = paths::physical(Path::new(field(project, "path")))?;
        if candidate == wanted || (repository.is_some() && storage::main_checkout(&candidate) == repository) {
            result = Some(project);
            break;
        }
    }
    trace!("project::at_path: found={}", result.is_some());
    Ok(result)
}

/// Read one text field of a project.
///
/// Parameters: project - the stored project; name - field name.
/// Returns: its text, empty when absent.
fn field<'a>(project: &'a Value, name: &str) -> &'a str {
    trace!("project::field: project=<private> name={name}");
    let result = project.get(name).and_then(Value::as_str).unwrap_or_default();
    trace!("project::field: result={result}");
    result
}
