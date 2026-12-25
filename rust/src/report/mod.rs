//! Read-only reports about the notes: repeated notes and shared task summaries.

mod duplicates;
pub mod json;
mod owners;

use crate::notes::storage;
use crate::trace;
use serde::Serialize;
use std::path::PathBuf;

/// Similarity from which two notes count as duplicates.
const DEFAULT_THRESHOLD: f64 = 0.82;

/// A report with its options.
#[derive(Debug, PartialEq)]
pub struct Request {
    kind: Kind,
    notes_file: Option<PathBuf>,
    json: bool,
}

/// What to report.
#[derive(Debug, PartialEq)]
enum Kind {
    /// Notes with nearly the same text.
    Duplicates { threshold: f64 },
    /// Task summaries saved on several notes.
    SharedSummaries,
}

impl Request {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the report, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("report::parse: arguments={arguments:?}");
        let (name, options) = arguments.split_first()?;
        let mut kind = match *name {
            "find-duplicates" | "fd" => Kind::Duplicates { threshold: DEFAULT_THRESHOLD },
            "audit-agent-tasks" | "ata" => Kind::SharedSummaries,
            _ => return None,
        };
        let (mut notes_file, mut json) = (None, false);
        let mut options = options.iter();
        while let Some(option) = options.next() {
            if *option == "--json" {
                json = true;
                continue;
            }
            let (name, value) = match option.split_once('=') {
                Some(pair) => pair,
                // A separate value starting with a dash is an option or a mistake.
                None => (*option, *options.next().filter(|value| !value.starts_with('-'))?),
            };
            match (name, &mut kind) {
                ("--notes-file", _) => {
                    notes_file = Some(value).filter(|path| !path.is_empty()).map(PathBuf::from);
                }
                ("--threshold", Kind::Duplicates { threshold }) => *threshold = value.parse().ok()?,
                _ => return None,
            }
        }
        let result = Some(Self { kind, notes_file, json });
        trace!("report::parse: result={result:?}");
        result
    }

    /// Print the report.
    ///
    /// Parameters: self - what to report.
    /// Returns: exit status zero, or why the notes could not be reported.
    pub fn run(&self) -> Result<u8, String> {
        trace!("report::run: self={self:?}");
        match self.kind {
            Kind::Duplicates { threshold } => {
                if !(0.0..=1.0).contains(&threshold) {
                    return Err("--threshold must be between 0.0 and 1.0".into());
                }
                let document = storage::open(self.notes_file.as_deref())?.read()?;
                let report = duplicates::find(&document, threshold);
                self.print(&report, duplicates::describe(&report));
            }
            Kind::SharedSummaries => {
                let document = storage::open(self.notes_file.as_deref())?.read()?;
                let report = owners::find(&document);
                self.print(&report, owners::describe(&report));
            }
        }
        trace!("report::run: result=0");
        Ok(0)
    }

    /// Print a report in the requested format.
    ///
    /// Parameters: self - chosen format; report - data for programs; text - version for people.
    /// Returns: nothing.
    fn print(&self, report: &impl Serialize, text: String) {
        trace!("report::print: self={self:?} report=<private> text=<private>");
        println!("{}", if self.json { json::line(report) } else { text });
        trace!("report::print: result=()");
    }
}

/// Round a score to three decimals.
///
/// Parameters: score - value from 0 to 1.
/// Returns: the rounded value.
fn rounded(score: f64) -> f64 {
    trace!("report::rounded: score={score}");
    let result = format!("{score:.3}").parse().unwrap_or(score);
    trace!("report::rounded: result={result}");
    result
}
