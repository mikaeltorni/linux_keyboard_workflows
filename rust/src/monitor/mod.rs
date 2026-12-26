//! What agents are doing, matched to the notes they work on.

mod attention;
mod clock;
mod handoff;
mod links;
mod memory;
mod paths;
mod poll;
mod probe;
mod published;
mod registry;
mod row;
mod source;
mod status;
mod terminal;

use crate::trace;
pub use poll::{PollRequest, Settings};

use links::{Links, Seen};
use row::{Row, rows};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;
use status::{Observed, Status};

/// Where the records come from. Given records replace the files.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Records {
    folder: PathBuf,
    agents: Option<Vec<Value>>,
    registry: Option<Vec<Value>>,
}

/// A request for the links between notes and sessions.
#[derive(Debug, Deserialize)]
pub struct LinksRequest {
    #[serde(default)]
    records: Records,
    seen: Seen,
}

/// A request for the status of each note's agent.
#[derive(Debug, Deserialize)]
pub struct StatusRequest {
    #[serde(default)]
    records: Records,
    seen: Observed,
}

/// A request for complete records.
#[derive(Debug, Deserialize)]
pub struct DetailsRequest {
    folder: PathBuf,
    live: BTreeSet<String>,
}

/// Saved sessions that a caller already holds.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Launches {
    registry: Vec<Value>,
    agents: Vec<Value>,
    live: registry::Live,
    notes: Vec<registry::Note>,
}

impl Records {
    /// Load both kinds of records.
    ///
    /// Parameters: self - where they come from.
    /// Returns: tracked agents and saved sessions.
    fn load(self) -> [std::sync::Arc<source::Records>; 2] {
        trace!("Records::load: folder={}", self.folder.display());
        let agents = source::given_or(self.agents, || source::agents(&self.folder));
        let saved = source::given_or(self.registry, || source::sessions(&self.folder));
        trace!("Records::load: result={} {}", agents.rows.len(), saved.rows.len());
        [agents, saved]
    }
}

impl LinksRequest {
    /// Link notes to sessions.
    ///
    /// Parameters: self - request.
    /// Returns: the links.
    pub fn answer(self) -> Links {
        trace!("LinksRequest::answer: notes={}", self.seen.notes.len());
        let [agents, saved] = self.records.load();
        let result = links::find(&agents.rows, &saved.rows, &self.seen);
        trace!("LinksRequest::answer: result={}", result.sessions.len());
        result
    }
}

impl StatusRequest {
    /// Describe each note's agent.
    ///
    /// Parameters: self - request.
    /// Returns: statuses by note.
    pub fn answer(self) -> BTreeMap<String, Status> {
        trace!("StatusRequest::answer: notes={}", self.seen.notes.len());
        let [agents, saved] = self.records.load();
        let result = status::statuses(&agents.rows, &saved.rows, &self.seen);
        trace!("StatusRequest::answer: result={}", result.len());
        result
    }
}

impl DetailsRequest {
    /// Collect complete records.
    ///
    /// Parameters: self - request.
    /// Returns: agents, live sessions and linked notes, or why a record is unusable.
    pub fn answer(self) -> Result<Value, String> {
        trace!("DetailsRequest::answer: folder={}", self.folder.display());
        let result = source::details(&self.folder, &self.live);
        trace!("DetailsRequest::answer: ok={}", result.is_ok());
        result
    }
}

impl Launches {
    /// Choose the session launched for each note.
    ///
    /// Parameters: self - request.
    /// Returns: positions of the chosen sessions, and the unclear notes.
    pub fn direct(self) -> Value {
        trace!("Launches::direct: registry={}", self.registry.len());
        let (saved, agents) = (rows(self.registry), rows(self.agents));
        let found = registry::select_direct(&saved, &agents, &self.live);
        let result = json!({"selected": positions(&saved, &found.selected), "ambiguous": found.ambiguous});
        trace!("Launches::direct: result={result}");
        result
    }

    /// Match notes to sessions launched for the same task without naming the note.
    ///
    /// Parameters: self - request.
    /// Returns: positions of sessions that match by command and by saved title.
    pub fn recovered(self) -> Value {
        trace!("Launches::recovered: registry={} notes={}", self.registry.len(), self.notes.len());
        let (saved, paths) = (rows(self.registry), paths::Paths::default());
        let command = registry::attachable(&saved, &self.notes, &paths);
        let title = registry::titled(&saved, &self.notes, &paths);
        let result = json!({"command": positions(&saved, &command), "title": positions(&saved, &title)});
        trace!("Launches::recovered: result={result}");
        result
    }
}

/// Convert chosen records to their places in the request.
///
/// Parameters: all - every record; chosen - records by note, borrowed from `all`.
/// Returns: places by note.
fn positions(all: &[Row], chosen: &BTreeMap<String, &Row>) -> BTreeMap<String, usize> {
    trace!("monitor::positions: all={} chosen={}", all.len(), chosen.len());
    let place = |row: &Row| all.iter().position(|other| std::ptr::eq(other, row));
    let result: BTreeMap<String, usize> =
        chosen.iter().filter_map(|(note, row)| Some((note.clone(), place(row)?))).collect();
    trace!("monitor::positions: result={}", result.len());
    result
}
