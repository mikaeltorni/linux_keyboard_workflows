//! Private saved commands, scoped by project and ranked by last use.
use crate::{notes::file, trace};
use caseless::default_case_fold_str;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::Path;

#[derive(Serialize, Deserialize)]
pub struct Command {
    pub command: String,
    pub scope: String,
    pub project_path: Option<String>,
    pub saved_at: f64,
    pub last_used_at: Option<f64>,
}

#[derive(Default)]
pub struct Commands(Vec<Command>);

/// Validate a command and discard irrelevant paths for global shortcuts.
/// Parameters: command - private shell text; scope - visibility; project - normalized working directory.
/// Returns: accepted visibility and optional directory or None for rejected entries.
fn scope_path(command: &str, scope: &str, project: Option<String>) -> Option<Option<String>> {
    trace!("scope_path: command=<private> scope={scope} project=<path>");
    let result = match scope {
        _ if command.trim().is_empty() => None,
        "global" => Some(None),
        "project" => project.filter(|path| !path.trim().is_empty()).map(Some),
        _ => None,
    };
    trace!("scope_path: result=<accepted:{}>", result.is_some());
    result
}

impl Commands {
    /// Read valid records independently, ignoring malformed rows.
    /// Parameters: path - saved command file; normalize - host path expansion.
    /// Returns: command list or the file error.
    pub fn load(
        path: &Path,
        mut normalize: impl FnMut(&str) -> Result<Option<String>, String>,
    ) -> Result<Self, String> {
        trace!(
            "Commands::load: path={} normalize=<callback>",
            path.display()
        );
        let mut commands = Vec::new();
        if let Some(Value::Object(mut doc)) = file::read(path)? {
            if let Some(Value::Array(rows)) = doc.remove("commands") {
                for mut row in rows {
                    if row.get("scope").and_then(Value::as_str) == Some("global") {
                        row["project_path"] = Value::Null;
                    }
                    let Ok(mut entry) = serde_json::from_value::<Command>(row) else {
                        continue;
                    };
                    entry.command = entry.command.trim().to_owned();
                    let project = entry
                        .project_path
                        .as_deref()
                        .map(&mut normalize)
                        .transpose()?
                        .flatten();
                    let Some(path) = scope_path(&entry.command, &entry.scope, project) else {
                        continue;
                    };
                    entry.project_path = path;
                    commands.push(entry);
                }
            }
        }
        trace!(
            "Commands::load: result=<{} private commands>",
            commands.len()
        );
        Ok(Self(commands))
    }

    /// Save a new shortcut, refresh its save date or record an existing use.
    /// Parameters: self - in-memory list; path - persistence target; command - private command; scope - visibility; project - normalized directory; timestamp - Unix time; used - record a selection only.
    /// Returns: whether the command changed or an atomic write error.
    pub fn update(
        &mut self,
        path: &Path,
        command: &str,
        scope: &str,
        project: Option<String>,
        timestamp: f64,
        used: bool,
    ) -> Result<bool, String> {
        trace!("Commands::update: self=<list> path={} command=<private> scope={scope} project=<path> timestamp={timestamp} used={used}",path.display());
        let command = if used { command } else { command.trim() };
        let Some(project_path) = scope_path(command, scope, project) else {
            trace!("Commands::update: result=false");
            return Ok(false);
        };
        let matching = self.0.iter_mut().find(|row| {
            row.command == command && row.scope == scope && row.project_path == project_path
        });
        match matching {
            Some(row) if used => row.last_used_at = Some(timestamp),
            Some(row) => row.saved_at = timestamp,
            None if used => {
                trace!("Commands::update: result=false");
                return Ok(false);
            }
            None => self.0.push(Command {
                command: command.to_owned(),
                scope: scope.to_owned(),
                project_path,
                saved_at: timestamp,
                last_used_at: None,
            }),
        }
        let doc = json!({"commands":self.0});
        file::replace(
            path,
            ".tmp",
            doc.as_object().expect("commands document is an object"),
        )?;
        trace!("Commands::update: result=true");
        Ok(true)
    }

    /// Return visible substring matches in stable order of use, then save time.
    /// Parameters: self - in-memory list; query - private filter; project - normalized directory.
    /// Returns: borrowed matching records.
    pub fn search(&self, query: &str, project: Option<&str>) -> Vec<&Command> {
        trace!("Commands::search: self=<list> query=<private> project=<path>");
        let needle = default_case_fold_str(query);
        let mut matches: Vec<_> = self
            .0
            .iter()
            .filter(|row| {
                (row.scope == "global" || row.project_path.as_deref() == project)
                    && default_case_fold_str(&row.command).contains(&needle)
            })
            .collect();
        matches.sort_by(|a, b| {
            b.last_used_at
                .is_some()
                .cmp(&a.last_used_at.is_some())
                .then_with(|| {
                    b.last_used_at
                        .unwrap_or(b.saved_at)
                        .partial_cmp(&a.last_used_at.unwrap_or(a.saved_at))
                        .unwrap_or(std::cmp::Ordering::Equal)
                })
        });
        trace!(
            "Commands::search: result=<{} private commands>",
            matches.len()
        );
        matches
    }
}
