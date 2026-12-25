//! `pa mark-in-progress-done`: move a finished note from In Progress to Done.
//!
//! Closing an agent session along with its note still belongs to the Python application.

use crate::notes::{entry, instant, storage, sync, Outcome};
use crate::report::json;
use crate::trace;
use serde::Serialize;
use std::path::PathBuf;

/// Finished notes kept when the caller names no limit.
const KEPT: usize = 200;

/// The note to finish and how many finished notes to keep.
#[derive(Debug, PartialEq)]
pub struct Request {
    note_id: String,
    notes_file: PathBuf,
    kept: Option<usize>,
}

/// The command's answer.
#[derive(Serialize)]
struct Reply<'a> {
    moved: bool,
    note_id: &'a str,
}

impl Request {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the request, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("done::parse: arguments={arguments:?}");
        let (&"mark-in-progress-done", options) = arguments.split_first()? else {
            return None;
        };
        let (mut note_id, mut notes_file, mut kept) = (None, None, Some(KEPT));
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
                "--done-max-entries" => kept = limit(value)?,
                _ => return None,
            }
        }
        let request = Self { note_id: note_id?, notes_file: notes_file?, kept };
        trace!("done::parse: result={request:?}");
        Some(request)
    }

    /// Move the note and print the answer.
    ///
    /// Parameters: self - the request.
    /// Returns: exit status zero when moved, otherwise one.
    pub fn run(&self) -> Result<u8, String> {
        trace!("done::run: self={self:?}");
        let moved = self.finish();
        if let Err(error) = &moved {
            eprintln!("pa: the note was not moved: {error}");
        }
        println!("{}", json::line(&Reply { moved: moved.is_ok(), note_id: &self.note_id }));
        let result = u8::from(moved.is_err());
        trace!("done::run: result={result}");
        Ok(result)
    }

    /// Save the move, then commit it when the notes belong to a repository.
    ///
    /// Parameters: self - the request.
    /// Returns: unit once saved, or why the note is unchanged.
    fn finish(&self) -> Outcome<()> {
        trace!("done::finish: self={self:?}");
        let store = storage::writable(Some(&self.notes_file))?;
        store.update(|document| {
            let now = instant::format_utc(instant::now());
            entry::finish(&mut document.fields, &self.note_id, self.kept, &now)
        })?;
        if let Some(config) = storage::repository(&store.path)? {
            if let Err(error) = sync::commit(&config, &store.path, "Move note between collections") {
                // The note itself is saved; the next change commits it too.
                eprintln!("pa: the note was moved, but not fully synchronized: {error}");
            }
        }
        trace!("done::finish: result=()");
        Ok(())
    }
}

/// Read the number of finished notes to keep.
///
/// Parameters: value - the option's text.
/// Returns: the limit, no limit for zero or less, or nothing for a spelling only Python accepts.
fn limit(value: &str) -> Option<Option<usize>> {
    trace!("done::limit: value={value}");
    let digits = value.strip_prefix('-').unwrap_or(value);
    let plain = !digits.is_empty() && digits.bytes().all(|byte| byte.is_ascii_digit());
    let result = match plain {
        true if digits.len() < value.len() => Some(None),
        true => value.parse().ok().map(|number| Some(number).filter(|&number| number > 0)),
        false => None,
    };
    trace!("done::limit: result={result:?}");
    result
}
