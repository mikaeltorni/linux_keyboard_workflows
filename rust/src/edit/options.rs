//! Command-line options of the note editing commands.

use crate::notes::instant;
use crate::phrase;
use crate::trace;
use std::path::PathBuf;

/// Priorities a note accepts.
const PRIORITIES: [&str; 3] = ["high", "medium", "low"];

/// A requested field value; the inner value is absent when the field is cleared.
pub type Change = Option<Option<String>>;

/// Values the user named; everything else stays as it is.
#[derive(Debug, Default, PartialEq)]
pub struct Options {
    pub note_id: Option<String>,
    pub notes_file: Option<PathBuf>,
    pub text: Option<String>,
    pub project: Change,
    pub deadline: Change,
    pub priority: Change,
    pub skills: Option<Vec<String>>,
    pub notify: Option<bool>,
}

impl Options {
    /// Read the options of one command.
    ///
    /// Parameters: arguments - options after the command name; updating - true for an
    ///   existing note, which also accepts an id and the clearing options.
    /// Returns: the options, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str], updating: bool) -> Option<Self> {
        trace!("Options::parse: arguments={arguments:?} updating={updating}");
        let mut result = Self::default();
        let mut arguments = arguments.iter();
        while let Some(argument) = arguments.next() {
            if updating && result.switch(argument)? {
                continue;
            }
            let (name, value) = match argument.split_once('=') {
                Some(pair) => pair,
                // A separate value starting with a dash is an option or a mistake.
                None => (*argument, *arguments.next().filter(|value| !value.starts_with('-'))?),
            };
            result.set(name, value, updating)?;
        }
        trace!("Options::parse: result={result:?}");
        Some(result)
    }

    /// Apply an option that takes no value.
    ///
    /// Parameters: self - options read so far; name - the argument.
    /// Returns: whether it was such an option, or nothing when it contradicts another one.
    fn switch(&mut self, name: &str) -> Option<bool> {
        trace!("Options::switch: self={self:?} name={name}");
        let field = match name {
            "--clear-project" => &mut self.project,
            "--clear-deadline" => &mut self.deadline,
            "--clear-priority" => &mut self.priority,
            "--clear-skills" => {
                let free = self.skills.as_ref().is_none_or(Vec::is_empty);
                self.skills = Some(Vec::new());
                return free.then_some(true);
            }
            "--notify" | "--clear-notify" => {
                let wanted = name == "--notify";
                return (self.notify.replace(wanted).unwrap_or(wanted) == wanted).then_some(true);
            }
            _ => {
                trace!("Options::switch: result=false");
                return Some(false);
            }
        };
        let free = !matches!(field, Some(Some(_)));
        *field = Some(None);
        trace!("Options::switch: free={free}");
        free.then_some(true)
    }

    /// Apply an option that takes a value.
    ///
    /// Parameters: self - options read so far; name, value - the option; updating - true for
    ///   an existing note.
    /// Returns: unit, or nothing for an unknown, invalid or contradicting option.
    fn set(&mut self, name: &str, value: &str, updating: bool) -> Option<()> {
        trace!("Options::set: self={self:?} name={name} value={value} updating={updating}");
        let field = match name {
            "--id" if updating => &mut self.note_id,
            "--text" => &mut self.text,
            "--notes-file" => {
                self.notes_file = Some(PathBuf::from(value));
                return Some(());
            }
            "--skill" => {
                // An empty list means that the skills were cleared.
                if self.skills.as_ref().is_some_and(Vec::is_empty) {
                    return None;
                }
                self.skills.get_or_insert_default().push(value.to_owned());
                return Some(());
            }
            "--project" => clearable(&mut self.project)?,
            "--priority" if PRIORITIES.contains(&value) => clearable(&mut self.priority)?,
            "--deadline" => {
                let moment = resolve_deadline(value)?;
                *clearable(&mut self.deadline)? = Some(moment);
                return Some(());
            }
            _ => return None,
        };
        *field = Some(value.to_owned());
        trace!("Options::set: result=()");
        Some(())
    }
}

/// Open a field for a value.
///
/// Parameters: field - the requested change.
/// Returns: its inner value, or nothing when the field was already cleared.
fn clearable(field: &mut Change) -> Option<&mut Option<String>> {
    trace!("options::clearable: field={field:?}");
    if *field == Some(None) {
        return None;
    }
    let result = field.get_or_insert_default();
    trace!("options::clearable: result={result:?}");
    Some(result)
}

/// Read a deadline.
///
/// Parameters: value - a stored moment or a phrase such as `next monday`.
/// Returns: the moment to store, or nothing for text the Python parser must handle: other
///   ISO spellings, which start with a year, and phrases it has to explain.
fn resolve_deadline(value: &str) -> Option<String> {
    trace!("options::resolve_deadline: value={value}");
    let year = value.trim_start().bytes().take(4).filter(u8::is_ascii_digit).count() == 4;
    let result = if is_stored_moment(value) {
        Some(value.to_owned())
    } else if year {
        None
    } else {
        phrase::deadline(value)
    };
    trace!("options::resolve_deadline: result={result:?}");
    result
}

/// Report whether a moment is spelled as notes store it: `2030-01-02T09:30+02:00`.
///
/// Parameters: value - the option's text.
/// Returns: true for a real moment in that form.
fn is_stored_moment(value: &str) -> bool {
    trace!("options::is_stored_moment: value={value}");
    let shape: String = value.chars().map(|c| if c.is_ascii_digit() { '0' } else { c }).collect();
    let shaped = ["+00:00", "-00:00", "+00:00:00", "-00:00:00"]
        .iter()
        .any(|offset| shape.strip_suffix(offset) == Some("0000-00-00T00:00"));
    let result = shaped && instant::parse(value).is_ok();
    trace!("options::is_stored_moment: result={result}");
    result
}
