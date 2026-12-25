//! The shortcut configuration file.

use super::{discover, features, Binding};
use crate::notes::paths;
use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashSet;
use std::path::{Path, PathBuf};

const TRIGGERS: [&str; 4] = ["`", "§", "±", "~"];

/// Where shortcuts come from.
#[derive(Debug, Deserialize)]
pub struct Source {
    /// Application folder, which relative configuration paths start from.
    pub project: PathBuf,
    /// Configuration file.
    pub config: PathBuf,
    /// Folder whose subfolders are projects.
    pub projects_root: PathBuf,
    /// Keys that open that folder.
    pub root_sequence: String,
    /// Enabled optional features, or nothing to read the installed choice.
    pub features: Option<Vec<String>>,
}

/// Everything the configuration defines.
#[derive(Debug, Serialize)]
pub struct Loaded {
    /// Key names or codes as configured; the service knows their numbers.
    pub section_keycodes: Value,
    pub section_chars: Vec<String>,
    pub bindings: Vec<Binding>,
    pub default_sound: Option<String>,
    pub command_variable_prefix: String,
    /// Warnings for the user.
    pub messages: Vec<String>,
}

impl Source {
    /// Describe the configuration of an installed application.
    ///
    /// Parameters: project - application folder.
    /// Returns: its `default.json` and the folder that contains the application.
    pub fn installed(project: &Path) -> Self {
        trace!("Source::installed: project={}", project.display());
        let result = Self {
            project: project.to_owned(),
            config: "default.json".into(),
            projects_root: project.parent().unwrap_or(project).to_owned(),
            root_sequence: "w".into(),
            features: None,
        };
        trace!("Source::installed: result={result:?}");
        result
    }

    /// Read the configuration and add shortcuts for other projects.
    ///
    /// Parameters: self - the source.
    /// Returns: the settings, or which value is invalid. An unreadable file yields built-in shortcuts.
    pub fn load(&self) -> Result<Loaded, String> {
        trace!("Source::load: self={self:?}");
        let mut messages = Vec::new();
        let path = self.project.join(&self.config);
        let data = match read(&path) {
            Ok(data) => data,
            Err(error) => {
                messages.push(format!("Warning: Could not read config at {}. Using built-in defaults. ({error})", path.display()));
                self.fallback()
            }
        };
        if data.get("char_overrides").is_some() {
            messages.push(
                "Note: 'char_overrides' are no longer needed and will be ignored. Keyboard layout detection now runs automatically.".into(),
            );
        }
        let excluded = self.excluded(data.get("excluded_project_paths"))?;
        let features = self.features.clone().unwrap_or_else(|| features::load(None));
        let mut bindings: Vec<Binding> = data
            .get("bindings")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter(|entry| match entry.get("feature") {
                None | Some(Value::Null) => true,
                Some(feature) => features.iter().any(|enabled| feature == enabled.as_str()),
            })
            .filter_map(Binding::parse)
            .collect();
        let found = discover::bindings(&self.projects_root, &self.root_sequence, &bindings, &mut messages);
        bindings.extend(found);
        bindings.retain(|binding| features::allows(&binding.action, &features) && !leads_to(binding, &excluded));
        let text = |name: &str| data.get(name).and_then(Value::as_str).filter(|value| !value.is_empty()).map(str::to_owned);
        let result = Loaded {
            section_keycodes: keycodes(&data),
            section_chars: triggers(data.get("section_chars")),
            bindings,
            default_sound: text("default_sound"),
            command_variable_prefix: text("command_variable_prefix").unwrap_or_else(|| "§".into()),
            messages,
        };
        trace!("Source::load: bindings={}", result.bindings.len());
        Ok(result)
    }

    /// Build the configuration used when the file is unreadable.
    ///
    /// Parameters: self - the source.
    /// Returns: a configuration with the most basic shortcuts.
    pub fn fallback(&self) -> Value {
        trace!("Source::fallback: self={self:?}");
        let result = json!({
            "section_keycodes": ["KEY_GRAVE"],
            "section_chars": TRIGGERS,
            "bindings": [
                {"sequence": self.root_sequence, "description": "Work directory",
                 "action": "change_directory", "path": self.projects_root.to_string_lossy()},
                {"sequence": "pa", "description": "Phrase automation project",
                 "action": "change_directory", "path": self.project.to_string_lossy()},
                {"sequence": "tn", "description": "Transform clipboard name",
                 "action": "transform_clipboard_name"},
            ],
        });
        trace!("Source::fallback: result={result}");
        result
    }

    /// Read the folders that must have no shortcut.
    ///
    /// Parameters: self - the source; configured - the configured list, if any.
    /// Returns: physical paths, or an error for anything but a list of paths.
    fn excluded(&self, configured: Option<&Value>) -> Result<HashSet<PathBuf>, String> {
        trace!("Source::excluded: configured={configured:?}");
        let invalid = || "excluded_project_paths must be a list of nonblank path strings".to_owned();
        let Some(configured) = configured else { return Ok(HashSet::new()) };
        let result = configured
            .as_array()
            .ok_or_else(invalid)?
            .iter()
            .map(|value| {
                let text = value.as_str().filter(|text| !text.trim().is_empty()).ok_or_else(invalid)?;
                let path = self.projects_root.join(paths::expand_user(Path::new(text)));
                paths::resolve(&path).map_err(|error| error.to_string())
            })
            .collect::<Result<HashSet<_>, _>>()?;
        trace!("Source::excluded: result={result:?}");
        Ok(result)
    }
}

/// Read a configuration file.
///
/// Parameters: path - JSON file.
/// Returns: its object, or why it is unusable.
pub fn read(path: &Path) -> Result<Value, String> {
    trace!("load::read: path={}", path.display());
    let text = std::fs::read_to_string(path).map_err(|error| error.to_string())?;
    let result: Value = serde_json::from_str(&text).map_err(|error| error.to_string())?;
    if !result.is_object() {
        return Err("the file does not contain a JSON object".into());
    }
    trace!("load::read: result=<{} bytes>", text.len());
    Ok(result)
}

/// Follow a renamed repository back to its former folder while only that one exists.
///
/// Parameters: path - configured folder.
/// Returns: the former folder, or the path unchanged.
pub fn existing_checkout(path: String) -> String {
    trace!("load::existing_checkout: path={path}");
    let former = path.strip_prefix("~/projects/").and_then(|rest| {
        let (parent, name) = rest.trim_end_matches('/').rsplit_once('/').map_or(("", rest.trim_end_matches('/')), |(parent, name)| (parent, name));
        let former = match name {
            "linux_agent_command_center" => "agent_command_center",
            "linux_coding_agents_status_bar" => "claude_code_status_bar",
            _ => return None,
        };
        Some(Path::new("~/projects").join(parent).join(former))
    });
    let result = match former {
        Some(former) if !paths::expand_user(Path::new(&path)).exists() && paths::expand_user(&former).is_dir() => {
            former.to_string_lossy().into_owned()
        }
        _ => path,
    };
    trace!("load::existing_checkout: result={result}");
    result
}

/// Report whether a shortcut opens one of some folders.
///
/// Parameters: binding - the shortcut; folders - physical paths.
/// Returns: true when it does.
fn leads_to(binding: &Binding, folders: &HashSet<PathBuf>) -> bool {
    trace!("load::leads_to: sequence={} folders={}", binding.sequence, folders.len());
    let path = binding.path.as_deref().filter(|_| binding.action == "change_directory" && !folders.is_empty());
    let result = path.and_then(|path| paths::resolve(Path::new(path)).ok()).is_some_and(|path| folders.contains(&path));
    trace!("load::leads_to: result={result}");
    result
}

/// Read the keys that start a shortcut.
///
/// Parameters: data - configuration.
/// Returns: the configured list or single value, or the key above Tab.
fn keycodes(data: &Value) -> Value {
    trace!("load::keycodes: parameters=<configuration>");
    let blank = |value: &&Value| {
        !matches!(value, Value::Null | Value::Bool(false)) && *value != "" && *value != &json!([]) && *value != &json!(0)
    };
    let result = data
        .get("section_keycodes")
        .filter(blank)
        .or_else(|| data.get("section_keycode"))
        .cloned()
        .unwrap_or_else(|| json!("KEY_GRAVE"));
    trace!("load::keycodes: result={result}");
    result
}

/// Read the characters that start a shortcut.
///
/// Parameters: configured - text or a list of texts.
/// Returns: the characters; none when the setting is absent, the usual ones when it is invalid.
fn triggers(configured: Option<&Value>) -> Vec<String> {
    trace!("load::triggers: configured={configured:?}");
    let result = match configured {
        None => Vec::new(),
        Some(Value::String(text)) => vec![text.clone()],
        Some(Value::Array(values)) => {
            values.iter().filter_map(Value::as_str).filter(|text| !text.is_empty()).map(str::to_owned).collect()
        }
        Some(_) => TRIGGERS.map(str::to_owned).to_vec(),
    };
    trace!("load::triggers: result={result:?}");
    result
}
