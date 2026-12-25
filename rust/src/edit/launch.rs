//! `pa add-in-progress`: record the prompt of a newly launched terminal agent.
//!
//! An unknown project folder goes to the Python application, which may ask for a name
//! and then starts this command again with `--project-id`.

use super::{closest, one_line, project, record};
use crate::notes::{instant, migrate, paths, storage, store::Document, validate, Outcome, FILTER_CATEGORIES};
use crate::report::json;
use crate::{python_app, trace};
use serde_json::{json, Value};
use std::ffi::OsString;
use std::path::Path;

/// Filter entry that selects notes without a value.
const FILTER_NONE: &str = "__none__";

/// The prompt and the agent that received it.
#[derive(Debug, Default, PartialEq)]
pub struct Launch {
    text: String,
    harness: Option<String>,
    model: Option<String>,
    effort: Option<String>,
    project_path: Option<String>,
    project_id: Option<String>,
}

impl Launch {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the launch, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("Launch::parse: arguments=<private>");
        let (&"add-in-progress", options) = arguments.split_first()? else {
            trace!("Launch::parse: result=None");
            return None;
        };
        let mut result = Self::default();
        let mut text = None;
        let mut options = options.iter();
        while let Some(option) = options.next() {
            let (name, value) = match option.split_once('=') {
                Some(pair) => pair,
                // A separate value starting with a dash is an option or a mistake.
                None => (*option, *options.next().filter(|value| !value.starts_with('-'))?),
            };
            let field = match name {
                "--text" => &mut text,
                "--harness" => &mut result.harness,
                "--model" => &mut result.model,
                "--effort" => &mut result.effort,
                "--project-path" => &mut result.project_path,
                "--project-id" => &mut result.project_id,
                _ => return None,
            };
            *field = Some(value.to_owned());
        }
        result.text = text?;
        trace!("Launch::parse: result=<private>");
        Some(result)
    }

    /// Store the prompt and print the note that now represents it.
    ///
    /// Parameters: self - the launch.
    /// Returns: exit status zero when stored, or why it was not.
    pub fn run(&self) -> Result<u8, String> {
        trace!("Launch::run: self=<private>");
        let store = storage::writable(None)?;
        let notes_file = store.path.to_string_lossy();
        let Ok(text) = one_line(&self.text) else {
            println!("{}", json::line(&json!({"note_id": null, "notes_file": notes_file, "similar_notes": []})));
            trace!("Launch::run: result=0");
            return Ok(0);
        };
        if let Some(effort) = self.effort.as_deref().filter(|effort| !validate::EFFORTS.contains(effort)) {
            return Err(format!("unknown note agent_effort: '{effort}'"));
        }
        let mut unknown = false;
        let added = store.update(|document| {
            let project = self.project(document);
            unknown = project.is_none() && self.has_unknown_folder();
            if unknown {
                // An error leaves the stored notes untouched.
                return Err("the project folder is unknown".into());
            }
            let similar = closest::find(document, &text);
            let id = self.append(document, &text, project.as_deref())?;
            self.show_in_filters(document, project.as_deref());
            Ok((id, similar))
        });
        if unknown {
            let arguments: Vec<OsString> = std::env::args_os().skip(1).collect();
            return python_app::replace_process(&arguments);
        }
        let (id, similar) = added?;
        record(&store, "Add note");
        println!("{}", json::line(&json!({"note_id": id, "notes_file": notes_file, "similar_notes": similar})));
        closest::show(&similar);
        trace!("Launch::run: result=0");
        Ok(0)
    }

    /// Find the project the agent works in.
    ///
    /// Parameters: self - the launch; document - stored notes.
    /// Returns: its id, or nothing when no stored project matches.
    fn project(&self, document: &Document) -> Option<String> {
        trace!("Launch::project: self=<private> document=<private>");
        let projects = document.fields.get("projects").and_then(Value::as_array).map_or(&[][..], Vec::as_slice);
        let found = match (&self.project_id, self.folder()) {
            (Some(id), _) => projects.iter().find(|project| project["id"] == **id),
            (None, Some(path)) => project::at_path(projects, path).unwrap_or_else(|error| {
                // The prompt matters more than its project tag.
                eprintln!("pa: the project was not identified: {error}");
                None
            }),
            (None, None) => None,
        };
        let result = found.and_then(|project| project["id"].as_str()).map(str::to_owned);
        trace!("Launch::project: result={result:?}");
        result
    }

    /// Name the working folder given by the launcher.
    ///
    /// Parameters: self - the launch.
    /// Returns: the folder, or nothing when it is absent or empty.
    fn folder(&self) -> Option<&str> {
        trace!("Launch::folder: self=<private>");
        let result = self.project_path.as_deref().filter(|path| !path.is_empty());
        trace!("Launch::folder: result={result:?}");
        result
    }

    /// Report whether the user should be asked about the folder.
    ///
    /// Parameters: self - the launch, whose folder matches no project.
    /// Returns: true for an existing folder that Python has not handled yet.
    fn has_unknown_folder(&self) -> bool {
        trace!("Launch::has_unknown_folder: self=<private>");
        let physical = self.folder().and_then(|path| paths::physical(Path::new(path)).ok());
        let result = self.project_id.is_none() && physical.is_some_and(|path| path.is_dir());
        trace!("Launch::has_unknown_folder: result={result}");
        result
    }

    /// Add the prompt after the other notes in progress.
    ///
    /// Parameters: self - the launch; document - stored notes; text - prompt on one line; project - its project id.
    /// Returns: the id of the new note, or why it could not be added.
    fn append(&self, document: &mut Document, text: &str, project: Option<&str>) -> Outcome<String> {
        trace!("Launch::append: self=<private> document=<private> text=<private> project={project:?}");
        let mut note = migrate::new_note(text, instant::now())?;
        note["project"] = project.into();
        note["agent_harness"] = self.harness.as_deref().into();
        note["agent_model"] = self.model.as_deref().into();
        note["agent_effort"] = self.effort.as_deref().into();
        note["terminal_launch"] = true.into();
        let id = note["id"].as_str().unwrap_or_default().to_owned();
        let notes = document.fields.get_mut("in_progress_notes").and_then(Value::as_array_mut);
        notes.ok_or("notes JSON field 'in_progress_notes' must be a list")?.push(note);
        trace!("Launch::append: result={id}");
        Ok(id)
    }

    /// Widen the active list filters that would hide the new note.
    ///
    /// Parameters: self - the launch; document - stored notes; project - project id of the new note.
    /// Returns: nothing. An empty filter shows everything and stays empty.
    fn show_in_filters(&self, document: &mut Document, project: Option<&str>) {
        trace!("Launch::show_in_filters: self=<private> document=<private> project={project:?}");
        let mut filters = FILTER_CATEGORIES.map(|category| (category, selected(document, category)));
        let mut widened = false;
        for (category, chosen) in &mut filters {
            let value = match *category {
                "projects" => project,
                "harness" => self.harness.as_deref(),
                "model" => self.model.as_deref(),
                "effort" => self.effort.as_deref(),
                _ => continue,
            };
            let value = value.filter(|value| !value.is_empty()).unwrap_or(FILTER_NONE);
            if !chosen.is_empty() && !chosen.iter().any(|item| item == value) {
                chosen.push(value.to_owned());
                widened = true;
            }
        }
        if widened {
            let stored = filters.into_iter().map(|(category, mut chosen)| {
                chosen.sort();
                chosen.dedup();
                (category.to_owned(), Value::from(chosen))
            });
            document.fields.insert("browse_filters".into(), Value::Object(stored.collect()));
        }
        trace!("Launch::show_in_filters: result=()");
    }
}

/// List the choices of one filter that still exist.
///
/// Parameters: document - stored notes; category - filter name.
/// Returns: the choices, without deleted projects, groups and tags.
fn selected(document: &Document, category: &str) -> Vec<String> {
    trace!("launch::selected: document=<private> category={category}");
    let choices = document.fields.get("browse_filters").and_then(|filters| filters.get(category));
    let choices = choices.and_then(Value::as_array).into_iter().flatten().filter_map(Value::as_str);
    let known = matches!(category, "projects" | "groups" | "tags")
        .then(|| document.fields.get(category).and_then(Value::as_array).map_or(&[][..], Vec::as_slice));
    let exists = |choice: &&str| {
        *choice == FILTER_NONE || known.is_none_or(|items| items.iter().any(|item| item["id"] == **choice))
    };
    let result: Vec<String> = choices.filter(exists).map(str::to_owned).collect();
    trace!("launch::selected: result={result:?}");
    result
}
