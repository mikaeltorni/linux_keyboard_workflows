//! Conflicts between local and fetched notes.

use super::super::{file, merge, Outcome};
use super::git::Git;
use crate::trace;
use serde_json::{Map, Value};

/// The notes document's name in the repository.
const NOTES: &str = "notes.json";

/// Which versions to combine and which one wins for other files.
#[derive(Debug)]
pub struct Sides<'a> {
    /// Revision whose notes win.
    pub base: &'a str,
    /// Revision whose additional notes are kept.
    pub other: &'a str,
    /// `git checkout` option for every other file.
    pub files: &'a str,
}

/// List files that Git could not merge.
///
/// Parameters: git - the repository.
/// Returns: their paths, empty when there are none or Git cannot tell.
pub fn list(git: Git) -> Vec<String> {
    trace!("conflicts::list: git={git:?}");
    let names = git.run(&["diff", "--name-only", "--diff-filter=U"]).unwrap_or_default();
    let result: Vec<String> =
        names.lines().map(str::trim).filter(|name| !name.is_empty()).map(String::from).collect();
    trace!("conflicts::list: result={result:?}");
    result
}

/// Resolve and stage every conflicted file.
///
/// Parameters: git - the repository; paths - conflicted files; sides - versions to use.
/// Returns: unit, or the first file that could not be resolved.
pub fn resolve(git: Git, paths: &[String], sides: &Sides) -> Outcome<()> {
    trace!("conflicts::resolve: git={git:?} paths={paths:?} sides={sides:?}");
    for path in paths {
        if path == NOTES {
            combine_notes(git, sides)?;
        } else {
            git.run(&["checkout", sides.files, "--", path])?;
        }
        git.run(&["add", "--", path])?;
    }
    trace!("conflicts::resolve: result=()");
    Ok(())
}

/// Write the notes of both versions to the working copy.
///
/// Parameters: git - the repository; sides - versions to use.
/// Returns: unit, or why neither version could be used.
fn combine_notes(git: Git, sides: &Sides) -> Outcome<()> {
    trace!("conflicts::combine_notes: git={git:?} sides={sides:?}");
    let (base, other) = (notes_at(git, sides.base), notes_at(git, sides.other));
    if base.is_none() && other.is_none() {
        return Err("both versions of notes.json are unreadable".into());
    }
    let mut notes = base.unwrap_or_default();
    if let Some(other) = other {
        merge::documents(&mut notes, &other);
    }
    file::replace(&git.0.join(NOTES), ".autopull.tmp", &notes)?;
    trace!("conflicts::combine_notes: result=()");
    Ok(())
}

/// Read the notes document of one revision.
///
/// Parameters: git - the repository; revision - commit or merge stage.
/// Returns: the document, or nothing when it is missing or damaged.
fn notes_at(git: Git, revision: &str) -> Option<Map<String, Value>> {
    trace!("conflicts::notes_at: git={git:?} revision={revision}");
    let text = git.run(&["show", &format!("{revision}:{NOTES}")]).ok();
    let result = text.and_then(|text| serde_json::from_str(&text).ok());
    trace!("conflicts::notes_at: found={}", result.is_some());
    result
}
