//! The project catalogue shared with Agent Command Center.

use super::{file, lock, paths, validate, Outcome};
use crate::trace;
use serde_json::{json, Map, Value};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::path::{Path, PathBuf};

const MAX_PROJECTS: usize = 50;
const CHANGED: &str = "project changed concurrently; reopen the project menu";
/// Project fields the catalogue owns; others stay with the notes document.
const OWNED: [&str; 10] = [
    "id", "name", "color", "path", "hidden", "workspace", "vibe", "cannot_one_agent", "label",
    "agent_codex_instance",
];
/// Folder names of Agent Command Center checkouts, current name first.
const CHECKOUTS: [&str; 2] = ["linux_agent_command_center", "agent_command_center"];
const BACKEND: &str = "scripts/acc_project_registry.py";

type Fields = Map<String, Value>;

/// The catalogue file of an installed Agent Command Center.
#[derive(Clone, Debug)]
pub struct Registry {
    path: PathBuf,
}

/// Project rows before and after an edit, as one interface saw them.
#[derive(Clone, Copy, Debug)]
pub struct Edit<'a> {
    /// Rows shown to the user before the edit.
    pub before: &'a [Value],
    /// Rows requested by the edit.
    pub after: &'a [Value],
    /// Rows stored in the notes document itself.
    pub legacy: &'a [Value],
    /// The notes document owning those rows.
    pub source: &'a Path,
}

impl Registry {
    /// Find the catalogue when Agent Command Center is available.
    ///
    /// Parameters: project - this application's folder, whose neighbours are searched.
    /// Returns: the catalogue, or nothing when notes keep their own projects.
    pub fn discover(project: Option<&Path>) -> Option<Self> {
        trace!("Registry::discover: project={project:?}");
        let variable = |name| std::env::var_os(name).filter(|value| !value.is_empty());
        let home = PathBuf::from(variable("HOME").unwrap_or_default());
        let mut backends = Vec::new();
        if let Some(configured) = variable("ACC_PROJECTS_BACKEND") {
            backends.push(PathBuf::from(configured));
        } else {
            backends.push(home.join(".local/bin/acc_project_registry.py"));
            if let Some(checkout) = variable("ACC_DIR") {
                backends.push(paths::expand_user(Path::new(&checkout)).join(BACKEND));
            }
            for parent in project.into_iter().flat_map(Path::ancestors) {
                backends.extend(CHECKOUTS.iter().map(|name| parent.join(name).join(BACKEND)));
            }
        }
        let found = backends.iter().any(|backend| backend.is_file());
        let result = found.then(|| Self {
            path: variable("ACC_PROJECTS_FILE").map_or_else(
                || {
                    let root = variable("XDG_CONFIG_HOME").map(PathBuf::from);
                    root.unwrap_or_else(|| home.join(".config"))
                        .join("agent-command-center/projects.json")
                },
                |path| paths::expand_user(Path::new(&path)),
            ),
        });
        trace!("Registry::discover: result={result:?}");
        result
    }

    /// Lay the shared catalogue over the rows of a notes document.
    ///
    /// Parameters: self - the catalogue; legacy - rows in the notes document; source - that document.
    /// Returns: the rows every interface should show.
    pub fn rows(&self, legacy: &[Value], source: &Path) -> Outcome<Vec<Value>> {
        trace!("Registry::rows: self={self:?} legacy={} source={}", legacy.len(), source.display());
        let result = overlay(&self.read()?, legacy, Some(source))?;
        trace!("Registry::rows: result={}", result.len());
        Ok(result)
    }

    /// Save one interface's edits while keeping concurrent ones.
    ///
    /// Parameters: self - the catalogue; edit - rows before and after.
    /// Returns: the rows now in effect, or which edit conflicts.
    pub fn merge(&self, edit: Edit) -> Outcome<Vec<Value>> {
        trace!("Registry::merge: self={self:?} edit=<private>");
        check(edit.after)?;
        if edit.before == edit.after {
            trace!("Registry::merge: result=unchanged");
            return Ok(edit.after.to_vec());
        }
        let parent = self.path.parent().unwrap_or(Path::new("."));
        std::fs::create_dir_all(parent)
            .map_err(|error| format!("cannot create {}: {error}", parent.display()))?;
        let mut name = self.path.clone().into_os_string();
        name.push(".lock");
        let _held = lock::exclusive(Path::new(&name), 0o666)?;
        let mut document = self.read()?;
        let result = if owns(&document, Some(edit.source))? {
            adopt(&mut document, edit)?;
            file::replace(&self.path, "", &document)?;
            overlay(&document, edit.after, Some(edit.source))?
        } else {
            edit.after.to_vec()
        };
        trace!("Registry::merge: result={}", result.len());
        Ok(result)
    }

    /// Read the catalogue file.
    ///
    /// Parameters: self - the catalogue.
    /// Returns: its fields, empty before the first save.
    fn read(&self) -> Outcome<Fields> {
        trace!("Registry::read: self={self:?}");
        let result = match file::read(&self.path)? {
            None => Fields::new(),
            Some(Value::Object(fields)) => fields,
            Some(_) => return Err("ACC project settings must be a JSON object".into()),
        };
        trace!("Registry::read: result=<private> fields={}", result.len());
        Ok(result)
    }
}

/// Report whether the catalogue belongs to a notes document.
///
/// Parameters: document - catalogue fields; source - notes document, when known.
/// Returns: true unless both name different files.
fn owns(document: &Fields, source: Option<&Path>) -> Outcome<bool> {
    trace!("registry::owns: document=<private> source={source:?}");
    let result = match (source, document.get("notes_source").and_then(Value::as_str)) {
        (Some(source), Some(stored)) => {
            let resolve = |path: &Path| paths::resolve(path).map_err(|error| error.to_string());
            resolve(source)? == resolve(Path::new(stored))?
        }
        _ => true,
    };
    trace!("registry::owns: result={result}");
    Ok(result)
}

/// Read a row's stable id.
///
/// Parameters: row - project row.
/// Returns: the id, or an empty string when malformed.
fn id(row: &Value) -> &str {
    row.get("id").and_then(Value::as_str).unwrap_or_default()
}

/// Read a row's repository as a physical path.
///
/// Parameters: row - project row, when one exists.
/// Returns: the path text, or nothing when the row has no repository.
fn repository(row: Option<&Value>) -> Outcome<Option<String>> {
    trace!("registry::repository: row={row:?}");
    let written = row.and_then(|row| row.get("path")).and_then(Value::as_str).unwrap_or_default();
    let result = if written.is_empty() {
        None
    } else {
        Some(paths::physical(Path::new(written))?.to_string_lossy().into_owned())
    };
    trace!("registry::repository: result={result:?}");
    Ok(result)
}

/// Check the catalogue fields used by every interface.
///
/// Parameters: rows - project rows.
/// Returns: unit, or the first problem.
fn check(rows: &[Value]) -> Outcome<()> {
    trace!("registry::check: rows={}", rows.len());
    if rows.len() > MAX_PROJECTS {
        return Err("projects must be a list of at most 50 entries".into());
    }
    let mut ids = HashSet::new();
    for row in rows {
        if id(row).is_empty() || !ids.insert(id(row)) {
            return Err("projects require unique stable ids".into());
        }
        let name = row.get("name").and_then(Value::as_str).unwrap_or_default();
        if super::text::strip(name).is_empty() {
            return Err("project name must not be blank".into());
        }
        if !validate::is_color(row.get("color")) {
            return Err("Color must contain three integer channels from 0 through 255".into());
        }
    }
    trace!("registry::check: result=()");
    Ok(())
}

/// Combine catalogue rows, notes rows and workspace overrides.
///
/// Parameters: document - catalogue fields; legacy - rows in the notes document; source - that document, when known.
/// Returns: the effective rows.
fn overlay(document: &Fields, legacy: &[Value], source: Option<&Path>) -> Outcome<Vec<Value>> {
    trace!("registry::overlay: document=<private> legacy={} source={source:?}", legacy.len());
    let shared = document.get("projects").filter(|_| owns(document, source).unwrap_or(false));
    owns(document, source)?;
    let mut rows: Vec<Value> = legacy.to_vec();
    if let Some(shared) = shared {
        rows = shared.as_array().ok_or("projects must be a list of at most 50 entries")?.clone();
        check(&rows)?;
        if document.get("notes_source").is_some_and(|stored| !stored.is_null()) {
            let known: HashSet<String> = rows.iter().map(|row| id(row).to_owned()).collect();
            let removed = removed(document);
            let missing = |row: &&Value| {
                !id(row).is_empty() && !known.contains(id(row)) && !removed.contains(id(row))
            };
            rows.extend(legacy.iter().filter(missing).cloned());
        }
        check(&rows)?;
    }
    let originals: HashMap<&str, &Value> = legacy.iter().map(|row| (id(row), row)).collect();
    let overrides = document.get("workspace_overrides").and_then(Value::as_object);
    let mut result = Vec::with_capacity(rows.len());
    for row in &rows {
        let fields = row.as_object().ok_or("projects must be objects")?;
        let mut updated: Fields = originals
            .get(id(row))
            .and_then(|original| original.as_object())
            .into_iter()
            .flatten()
            .filter(|(name, _)| !OWNED.contains(&name.as_str()))
            .map(|(name, value)| (name.clone(), value.clone()))
            .collect();
        updated.extend(fields.clone());
        let path = if overrides.is_some_and(|overrides| !overrides.is_empty()) {
            repository(Some(row))?
        } else {
            None
        };
        match path.and_then(|path| overrides?.get(&path)) {
            None => (),
            Some(Value::Null) => drop(updated.shift_remove("workspace")),
            Some(number) if validate::in_range(number, 1, 10) => {
                updated.insert("workspace".into(), number.clone());
            }
            Some(_) => return Err("workspace must be an integer from 1 through 10".into()),
        }
        result.push(Value::Object(updated));
    }
    trace!("registry::overlay: result={}", result.len());
    Ok(result)
}

/// List the projects deleted from the catalogue.
///
/// Parameters: document - catalogue fields.
/// Returns: their ids in stored order.
fn removed(document: &Fields) -> BTreeSet<String> {
    trace!("registry::removed: document=<private>");
    let result: BTreeSet<String> = document
        .get("removed_projects")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(|id| id.as_str().map(String::from))
        .collect();
    trace!("registry::removed: result={result:?}");
    result
}

/// Store an edit in the catalogue, following moved repositories.
///
/// Parameters: document - catalogue fields, held under its lock; edit - rows before and after.
/// Returns: unit, or which edit conflicts.
fn adopt(document: &mut Fields, edit: Edit) -> Outcome<()> {
    trace!("registry::adopt: document=<private> edit=<private>");
    let result = merge_rows(&overlay(document, edit.legacy, None)?, edit.before, edit.after)?;
    let kept: HashMap<&str, &Value> = result.iter().map(|row| (id(row), row)).collect();
    let overrides = document.entry("workspace_overrides").or_insert_with(|| json!({}));
    let overrides = overrides.as_object_mut().ok_or("workspace overrides must be an object")?;
    for old in edit.before {
        let replacement = kept.get(id(old)).copied();
        let written = |row: Option<&Value>| row.and_then(|row| row.get("path")).cloned();
        if written(Some(old)) == written(replacement) {
            continue;
        }
        let Some(previous) = repository(Some(old))? else { continue };
        if let Some(workspace) = overrides.shift_remove(&previous) {
            if let Some(moved) = repository(replacement)? {
                overrides.insert(moved, workspace);
            }
        }
    }
    let mut removed = removed(document);
    removed.extend(edit.before.iter().map(id).filter(|id| !kept.contains_key(id)).map(String::from));
    for row in edit.after {
        removed.remove(id(row));
    }
    document.insert("projects".into(), Value::Array(result));
    document.insert("removed_projects".into(), json!(removed));
    document.entry("notes_source").or_insert_with(|| json!(edit.source.to_string_lossy()));
    trace!("registry::adopt: result=()");
    Ok(())
}

/// Apply only the requested changes to the latest rows.
///
/// Parameters: current - latest rows; before, after - rows around the edit.
/// Returns: the merged rows in order, or which edit conflicts.
fn merge_rows(current: &[Value], before: &[Value], after: &[Value]) -> Outcome<Vec<Value>> {
    trace!(
        "registry::merge_rows: current={} before={} after={}",
        current.len(), before.len(), after.len()
    );
    let index = |rows: &[Value]| -> HashMap<String, Value> {
        rows.iter().map(|row| (id(row).to_owned(), row.clone())).collect()
    };
    let (original, desired) = (index(before), index(after));
    let mut merged: Fields =
        current.iter().map(|row| (id(row).to_owned(), row.clone())).collect();
    for old in before.iter().filter(|old| !desired.contains_key(id(old))) {
        if merged.get(id(old)).is_some_and(|latest| latest != old) {
            return Err(CHANGED.into());
        }
        merged.shift_remove(id(old));
    }
    for new in after {
        match (original.get(id(new)), merged.get_mut(id(new))) {
            (None, Some(latest)) if latest != new => {
                return Err("project id changed concurrently".into());
            }
            (None, _) => drop(merged.insert(id(new).to_owned(), new.clone())),
            (Some(old), None) if old != new => {
                return Err("project was removed concurrently".into());
            }
            (Some(_), None) => (),
            (Some(old), Some(latest)) => merge_fields(latest, old, new)?,
        }
    }
    let order = |rows: &[Value]| rows.iter().map(|row| id(row).to_owned()).collect::<Vec<_>>();
    let mut order =
        if order(before) != order(after) { order(after) } else { order(current) };
    let listed: HashSet<String> = order.iter().cloned().collect();
    order.extend(merged.keys().filter(|id| !listed.contains(*id)).cloned());
    let result: Vec<Value> = order.iter().filter_map(|id| merged.get(id).cloned()).collect();
    check(&result)?;
    trace!("registry::merge_rows: result={}", result.len());
    Ok(result)
}

/// Apply the changed fields of one project.
///
/// Parameters: latest - row to edit; old, new - the row around the edit.
/// Returns: unit, or a conflict when someone else changed the same field.
fn merge_fields(latest: &mut Value, old: &Value, new: &Value) -> Outcome<()> {
    trace!("registry::merge_fields: latest={latest} old={old} new={new}");
    let (Some(latest), Some(old), Some(new)) =
        (latest.as_object_mut(), old.as_object(), new.as_object())
    else {
        return Err("projects must be objects".into());
    };
    let names = old.keys().chain(new.keys().filter(|name| !old.contains_key(*name)));
    for name in names.filter(|name| old.get(*name) != new.get(*name)) {
        let (now, requested) = (latest.get(name), new.get(name));
        if now != old.get(name) && now != requested {
            return Err(CHANGED.into());
        }
        match requested {
            Some(value) => drop(latest.insert(name.clone(), value.clone())),
            None => drop(latest.shift_remove(name)),
        }
    }
    trace!("registry::merge_fields: result=()");
    Ok(())
}
