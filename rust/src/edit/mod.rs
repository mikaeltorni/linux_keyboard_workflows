//! `pa note-add` and `pa note-update`: single note changes for coding agents.
//!
//! Python resolves spoken deadlines such as "next Monday" and then starts this program.

mod closest;
mod options;
mod project;

use crate::notes::store::{Document, Store};
use crate::notes::{backup, entry, instant, migrate, storage, sync, text, Outcome};
use crate::report::json;
use crate::trace;
use options::Options;
use serde_json::{json, Map, Value};
use std::path::PathBuf;

/// Collections whose notes an agent may change, in search order.
const EDITABLE: [&str; 4] = ["current_notes", "in_progress_notes", "scheduled_notes", "blocked_notes"];

/// One requested change.
#[derive(Debug, PartialEq)]
pub enum Request {
    Add { text: String, options: Options },
    Update { note_id: String, options: Options },
}

impl Request {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the request, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("edit::parse: arguments={arguments:?}");
        let (command, rest) = arguments.split_first()?;
        let result = match *command {
            "note-add" => {
                let mut options = Options::parse(rest, false)?;
                Self::Add { text: options.text.take()?, options }
            }
            "note-update" => {
                let mut options = Options::parse(rest, true)?;
                Self::Update { note_id: options.note_id.take()?, options }
            }
            _ => return None,
        };
        trace!("edit::parse: result={result:?}");
        Some(result)
    }

    /// Change the note and print the stored result.
    ///
    /// Parameters: self - the request.
    /// Returns: exit status zero when saved, otherwise one.
    pub fn run(&self) -> Result<u8, String> {
        trace!("edit::run: self={self:?}");
        let answer = match self {
            Self::Add { text, options } => add(text, options),
            Self::Update { note_id, options } => update(note_id, options),
        };
        let result = match &answer {
            Ok(answer) => {
                println!("{}", json::line(answer));
                0
            }
            Err(error) => {
                eprintln!("{}", json::line(&json!({ "status": "error", "detail": error })));
                1
            }
        };
        trace!("edit::run: result={result}");
        Ok(result)
    }
}

/// Add one note at the end of the to-do list.
///
/// Parameters: text - the task; options - its other fields.
/// Returns: the answer to print, or why nothing was added.
fn add(text: &str, options: &Options) -> Outcome<Value> {
    trace!("edit::add: text=<private> options={options:?}");
    let text = one_line(text)?;
    let store = open(options)?;
    let (copy, note, similar) = store.update(|document| {
        let project = requested_project(document, options)?;
        let mut note = migrate::new_note(&text, instant::now())?;
        let fields = note.as_object_mut().ok_or("the note must be an object")?;
        apply(fields, options, project)?;
        let copy = store.path.exists().then(|| backup::create(&store.path)).transpose()?;
        let similar = closest::find(document, &text);
        let notes = document.fields.get_mut("current_notes").and_then(Value::as_array_mut);
        notes.ok_or("notes JSON field 'current_notes' must be a list")?.push(note.clone());
        Ok((copy, note, similar))
    })?;
    record(&store, options, "Add note");
    if !similar.is_empty() {
        eprintln!("Closest existing notes:");
    }
    for match_ in &similar {
        eprintln!("  {:.3} [{}] {}", match_.score, match_.collection, match_.text);
    }
    let result = json!({
        "status": "added",
        "notes_file": store.path.to_string_lossy(),
        "backup_file": copy.map(shown),
        "note": pick(&note, &["id", "text", "project", "deadline", "priority", "dispatch_skills"]),
        "similar_notes": similar,
    });
    trace!("edit::add: result=<private>");
    Ok(result)
}

/// Change the named fields of one open note.
///
/// Parameters: id - the note; options - fields to change.
/// Returns: the answer to print, or why nothing was changed.
fn update(id: &str, options: &Options) -> Outcome<Value> {
    trace!("edit::update: id={id} options={options:?}");
    if *options == (Options { notes_file: options.notes_file.clone(), ..Options::default() }) {
        return Err("at least one field must be supplied".into());
    }
    let text = options.text.as_deref().map(one_line).transpose()?;
    let store = open(options)?;
    let (copy, collection, note) = store.update(|document| {
        let project = requested_project(document, options)?;
        let place = |&collection: &&'static str| {
            let mut notes = document.notes(collection).iter();
            let at = notes.position(|note| note.get("id").and_then(Value::as_str) == Some(id))?;
            Some((collection, at))
        };
        let (collection, at) =
            EDITABLE.iter().find_map(place).ok_or_else(|| format!("unknown editable note id: {id}"))?;
        let mut note = document.notes(collection)[at].clone();
        let fields = note.as_object_mut().ok_or("the note must be an object")?;
        entry::complete(fields);
        if let Some(text) = &text {
            if fields["text"].as_str() != Some(text) {
                fields["edited_at"] = instant::format_utc(instant::now()).into();
            }
            fields["text"] = text.as_str().into();
        }
        apply(fields, options, project)?;
        let copy = backup::create(&store.path)?;
        document.fields[collection][at] = note.clone();
        Ok((copy, collection, note))
    })?;
    record(&store, options, "Update note");
    let result = json!({
        "status": "updated",
        "notes_file": store.path.to_string_lossy(),
        "backup_file": shown(copy),
        "collection": collection,
        "note": pick(&note, &["id", "text", "project", "deadline", "notify", "priority", "dispatch_skills"]),
    });
    trace!("edit::update: result=<private>");
    Ok(result)
}

/// Open the notes named by the user, or those of the running application.
///
/// Parameters: options - the command's options.
/// Returns: the store, or why it could not be opened.
fn open(options: &Options) -> Outcome<Store> {
    trace!("edit::open: options={options:?}");
    let mut store = storage::writable(options.notes_file.as_deref())?;
    if options.notes_file.is_some() {
        // A named file stands alone; text files beside it are not its older version.
        (store.legacy_current, store.legacy_used) = (None, None);
    }
    trace!("edit::open: result={store:?}");
    Ok(store)
}

/// Commit a saved change when the notes belong to a repository.
///
/// Parameters: store - the changed notes; options - the command's options; message - commit subject.
/// Returns: nothing; a failure is reported, because the next change commits this one too.
fn record(store: &Store, options: &Options, message: &str) {
    trace!("edit::record: store={store:?} options={options:?} message={message}");
    if options.notes_file.is_none() {
        let committed = storage::repository(&store.path)
            .and_then(|config| config.map_or(Ok(()), |config| sync::commit(&config, &store.path, message)));
        if let Err(error) = committed {
            eprintln!("pa: the note was saved, but not fully synchronized: {error}");
        }
    }
    trace!("edit::record: result=()");
}

/// Find the project named on the command line.
///
/// Parameters: document - stored notes; options - requested values.
/// Returns: its id, nothing when none is wanted, or that no project matches.
fn requested_project(document: &Document, options: &Options) -> Outcome<Option<String>> {
    trace!("edit::requested_project: document=<private> options={options:?}");
    let selector = options.project.as_ref().and_then(Option::as_deref);
    let result = selector.map_or(Ok(None), |text| project::resolve(&document.fields, text));
    trace!("edit::requested_project: result={result:?}");
    result
}

/// Set the requested fields other than the text.
///
/// Parameters: note - fields to change; options - requested values; project - id of the requested one.
/// Returns: unit, or why a value does not fit.
fn apply(note: &mut Map<String, Value>, options: &Options, project: Option<String>) -> Outcome<()> {
    trace!("edit::apply: note=<private> options={options:?} project={project:?}");
    if options.project.is_some() {
        note["project"] = project.into();
    }
    if let Some(deadline) = &options.deadline {
        if deadline.is_some() && !note["event_date"].is_null() {
            return Err("event notes cannot also carry a deadline".into());
        }
        note["deadline"] = deadline.clone().into();
        note["notified_at"] = Value::Null;
    }
    if let Some(notify) = options.notify {
        if notify && note["notify"] == false {
            note["notified_at"] = Value::Null;
        }
        note["notify"] = notify.into();
    }
    if let Some(priority) = &options.priority {
        note["priority"] = priority.clone().into();
    }
    if let Some(skills) = &options.skills {
        let mut names: Vec<&str> = Vec::new();
        for name in skills.iter().map(|name| text::strip(name)) {
            if !name.is_empty() && !names.contains(&name) {
                names.push(name);
            }
        }
        note["dispatch_skills"] = names.into();
    }
    trace!("edit::apply: result=()");
    Ok(())
}

/// Join a task's words with single spaces.
///
/// Parameters: value - text from the command line.
/// Returns: one line of text, or that it is blank.
fn one_line(value: &str) -> Outcome<String> {
    trace!("edit::one_line: value=<private>");
    let words: Vec<&str> = value.split(text::is_space).filter(|word| !word.is_empty()).collect();
    let result = words.join(" ");
    trace!("edit::one_line: blank={}", result.is_empty());
    if result.is_empty() { Err("note text must not be blank".into()) } else { Ok(result) }
}

/// Copy the fields an answer shows.
///
/// Parameters: note - the stored note; names - fields in printed order.
/// Returns: an object with those fields.
fn pick(note: &Value, names: &[&str]) -> Value {
    trace!("edit::pick: note=<private> names={names:?}");
    let result = names.iter().map(|&name| (name.to_owned(), note[name].clone())).collect::<Map<_, _>>();
    trace!("edit::pick: result=<private>");
    result.into()
}

/// Write a path as text.
///
/// Parameters: path - the path.
/// Returns: its text.
fn shown(path: PathBuf) -> String {
    trace!("edit::shown: path={}", path.display());
    let result = path.to_string_lossy().into_owned();
    trace!("edit::shown: result={result}");
    result
}
