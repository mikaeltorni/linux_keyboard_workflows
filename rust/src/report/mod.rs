//! Reports about the notes: repeated notes and shared task summaries.

mod duplicates;
pub mod json;
mod owners;

use crate::notes::{storage, sync, Outcome};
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
    SharedSummaries {
        /// Whether every note but the owner loses the summary.
        fix: bool,
    },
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
            "audit-agent-tasks" | "ata" => Kind::SharedSummaries { fix: false },
            _ => return None,
        };
        let (mut notes_file, mut json) = (None, false);
        let mut options = options.iter();
        while let Some(option) = options.next() {
            match (*option, &mut kind) {
                ("--json", _) => {
                    json = true;
                    continue;
                }
                ("--fix", Kind::SharedSummaries { fix }) => {
                    *fix = true;
                    continue;
                }
                _ => {}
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
                ("--threshold", Kind::Duplicates { threshold }) => {
                    *threshold = value.parse().ok()?
                }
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
            Kind::SharedSummaries { fix: true } => {
                let report = self.repair()?;
                self.print(&report, owners::describe(&report));
            }
            Kind::SharedSummaries { fix: false } => {
                let document = storage::open(self.notes_file.as_deref())?.read()?;
                let report = owners::find(&document);
                self.print(&report, owners::describe(&report));
            }
        }
        trace!("report::run: result=0");
        Ok(0)
    }

    /// Leave every shared summary with its owner, and commit the change.
    ///
    /// Parameters: self - which notes to repair.
    /// Returns: what was cleared, or why nothing was.
    fn repair(&self) -> Outcome<owners::Report> {
        trace!("report::repair: self={self:?}");
        let store = storage::writable(self.notes_file.as_deref())?;
        let mut result = owners::find(&store.read()?);
        if !result.conflicts.is_empty() {
            // The notes can change before the lock is taken, so look again.
            result = store.update(|document| Ok(owners::repair(document)))?;
            if let Some(config) = storage::repository(&store.path)? {
                let message = "Clear duplicated agent task summary";
                if let Err(error) = sync::commit(&config, &store.path, message) {
                    // The notes are saved; the next change commits them too.
                    eprintln!("pa: the notes were repaired, but not fully synchronized: {error}");
                }
            }
        }
        result.fixed = true;
        trace!("report::repair: conflicts={}", result.conflicts.len());
        Ok(result)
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
pub fn rounded(score: f64) -> f64 {
    trace!("report::rounded: score={score}");
    let result = format!("{score:.3}").parse().unwrap_or(score);
    trace!("report::rounded: result={result}");
    result
}
