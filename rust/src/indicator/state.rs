//! What the item and its menu currently show.

use crate::trace;
use std::sync::{Arc, Mutex, MutexGuard, PoisonError};

/// Contents shared by the two D-Bus objects.
#[derive(Default)]
pub struct State {
    pub active: bool,
    pub label: String,
    /// Menu rows and their IDs, which are never reused.
    pub rows: Vec<(i32, String)>,
    pub revision: u32,
    last_id: i32,
}

pub type Shared = Arc<Mutex<State>>;

/// Lock the shared contents.
///
/// Parameters: shared - contents of the item.
/// Returns: the held lock.
pub fn lock(shared: &Shared) -> MutexGuard<'_, State> {
    trace!("lock: shared=state");
    let guard = shared.lock().unwrap_or_else(PoisonError::into_inner);
    trace!("lock: held");
    guard
}

impl State {
    /// Show a job summary: the header after its dash, with all lines as rows.
    ///
    /// Parameters: self - contents; body - header line and detail lines.
    /// Returns: nothing.
    pub fn show(&mut self, body: &str) {
        trace!("State::show: length={}", body.len());
        let header = body.split('\n').next().unwrap_or_default();
        let summary = header.split_once(" — ").map_or("", |(_, summary)| summary);
        self.label = summary.to_owned();
        self.rows.clear();
        for text in body.split('\n') {
            self.last_id += 1;
            // A single underscore would mark a keyboard shortcut.
            self.rows.push((self.last_id, text.replace('_', "__")));
        }
        self.revision += 1;
        self.active = true;
        trace!("State::show: revision={}", self.revision);
    }
}
