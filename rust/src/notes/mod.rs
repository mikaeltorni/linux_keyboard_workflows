//! The shared notes document: read, upgrade, check, merge and save.
//!
//! The Python application and these tools use the same file, the same lock
//! and the same project catalogue, so either may write at any time. Fields
//! this revision does not know are always carried through unchanged.

pub mod backup;
pub mod completion;
pub mod duration;
pub mod entry;
pub mod file;
pub mod instant;
pub mod lock;
pub mod lookup;
pub mod merge;
pub mod migrate;
pub mod note_edits;
pub mod paths;
pub mod recurrence;
pub mod registry;
pub mod service;
pub mod session;
pub mod storage;
pub mod store;
pub mod sync;
pub mod text;
pub mod title;
pub mod validate;

/// A failure described for the user.
pub type Outcome<T> = Result<T, String>;

/// Schema version written by this revision.
pub const SCHEMA_VERSION: i64 = 23;
/// Note collections in their stored order.
pub const COLLECTIONS: [&str; 6] = [
    "current_notes",
    "in_progress_notes",
    "scheduled_notes",
    "blocked_notes",
    "used_notes",
    "done_notes",
];
/// Browse filter dimensions in their stored order.
pub const FILTER_CATEGORIES: [&str; 6] = ["projects", "groups", "tags", "harness", "model", "effort"];

/// Collections holding tasks that are still open.
pub const ACTIVE_COLLECTIONS: [&str; 4] =
    ["current_notes", "in_progress_notes", "scheduled_notes", "blocked_notes"];
