//! `pa mark-in-progress-transferred`: hand a note's work to another agent.

use crate::notes::entry::{mark_transferred, Receiver};
use crate::notes::{storage, sync, text::strip, Outcome};
use crate::report::json;
use crate::trace;
use serde::Serialize;
use serde_json::{Number, Value};
use std::path::PathBuf;

/// Reasoning levels an agent accepts.
const EFFORTS: [&str; 6] = ["low", "medium", "high", "xhigh", "max", "ultra"];

/// The note to mark and the agent receiving it.
#[derive(Debug, Default, PartialEq)]
pub struct Request {
    note_id: String,
    notes_file: PathBuf,
    harness: String,
    model: String,
    effort: String,
    worktree: String,
    instance: Option<Number>,
}

/// The command's answer.
#[derive(Serialize)]
struct Reply<'a> {
    marked: bool,
    note_id: &'a str,
}

impl Request {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the request, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("transfer::parse: arguments={arguments:?}");
        let (&"mark-in-progress-transferred", options) = arguments.split_first()? else {
            return None;
        };
        let mut request = Self::default();
        let (mut note_id, mut notes_file) = (None, None);
        let mut options = options.iter();
        while let Some(option) = options.next() {
            let (name, value) = match option.split_once('=') {
                Some(pair) => pair,
                // A separate value starting with a dash is an option or a mistake.
                None => (*option, *options.next().filter(|value| !value.starts_with('-'))?),
            };
            match name {
                "--id" => note_id = Some(value.to_owned()),
                "--notes-file" => notes_file = Some(PathBuf::from(value)),
                "--harness" => request.harness = value.to_owned(),
                "--model" => request.model = value.to_owned(),
                "--effort" => request.effort = value.to_owned(),
                "--worktree" => request.worktree = value.to_owned(),
                "--codex-instance" => request.instance = instance(value)?,
                _ => return None,
            }
        }
        (request.note_id, request.notes_file) = (note_id?, notes_file?);
        trace!("transfer::parse: result={request:?}");
        Some(request)
    }

    /// Mark the note and print the answer.
    ///
    /// Parameters: self - the request.
    /// Returns: exit status zero when marked, otherwise one.
    pub fn run(&self) -> Result<u8, String> {
        trace!("transfer::run: self={self:?}");
        let marked = self.mark();
        if let Err(error) = &marked {
            eprintln!("pa: the note was not marked: {error}");
        }
        println!("{}", json::line(&Reply { marked: marked.is_ok(), note_id: &self.note_id }));
        let result = u8::from(marked.is_err());
        trace!("transfer::run: result={result}");
        Ok(result)
    }

    /// Save the transfer, then commit it when the notes belong to a repository.
    ///
    /// Parameters: self - the request.
    /// Returns: unit once saved, or why the note is unchanged.
    fn mark(&self) -> Outcome<()> {
        trace!("transfer::mark: self={self:?}");
        let receiver = self.receiver()?;
        let wanted = strip(&self.note_id);
        if wanted.is_empty() {
            return Err("the note id is empty".into());
        }
        let store = storage::writable(Some(&self.notes_file))?;
        store.update(|document| {
            let notes = document.fields.get_mut("in_progress_notes").and_then(Value::as_array_mut);
            let note = notes
                .into_iter()
                .flatten()
                .filter_map(Value::as_object_mut)
                .find(|note| note.get("id").and_then(Value::as_str) == Some(wanted));
            mark_transferred(note.ok_or("no in-progress note has this id")?, receiver.as_ref());
            Ok(())
        })?;
        let message = match receiver {
            Some(_) => "Retarget transferred note",
            None => "Mark note transferred",
        };
        if let Some(config) = storage::repository(&store.path)? {
            if let Err(error) = sync::commit(&config, &store.path, message) {
                // The note itself is saved; the next change commits it too.
                eprintln!("pa: the note was marked, but not fully synchronized: {error}");
            }
        }
        trace!("transfer::mark: result=()");
        Ok(())
    }

    /// Check the receiving agent.
    ///
    /// Parameters: self - the request.
    /// Returns: the agent, nothing when only the transfer is recorded, or what is wrong with it.
    fn receiver(&self) -> Outcome<Option<Receiver>> {
        trace!("transfer::receiver: self={self:?}");
        let text = |value: &str| Some(strip(value).to_owned()).filter(|value| !value.is_empty());
        let Some(harness) = text(&self.harness) else {
            trace!("transfer::receiver: result=None");
            return Ok(None);
        };
        if self.instance.as_ref().is_some_and(|number| number.to_string().starts_with('-')) {
            return Err("the Codex instance must be a positive number".into());
        }
        let effort = text(&self.effort).map(|effort| effort.to_lowercase());
        if let Some(effort) = effort.as_deref().filter(|effort| !EFFORTS.contains(effort)) {
            return Err(format!("unknown reasoning effort: {effort}"));
        }
        let result = Receiver {
            instance: self.instance.clone().filter(|_| harness == "ca"),
            harness,
            model: text(&self.model),
            effort,
            worktree: text(&self.worktree),
        };
        trace!("transfer::receiver: result={result:?}");
        Ok(Some(result))
    }
}

/// Read a Codex account number.
///
/// Parameters: value - the option's text.
/// Returns: the number, no number for zero, or nothing for a spelling only Python accepts.
fn instance(value: &str) -> Option<Option<Number>> {
    trace!("transfer::instance: value={value}");
    let digits = value.strip_prefix('-').unwrap_or(value);
    let plain = !digits.is_empty() && digits.bytes().all(|byte| byte.is_ascii_digit());
    let result = match value {
        "0" => Some(None),
        _ if plain && !digits.starts_with('0') => value.parse().ok().map(Some),
        _ => None,
    };
    trace!("transfer::instance: result={result:?}");
    result
}
