//! Stages that outlive the terminal that showed them.
//!
//! A restart closes the terminals of interrupted, blocked and drafting agents.
//! Their notes keep showing that stage until the agent runs again.

use super::clock::Moment;
use super::status::{Phase, Status};
use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value, json};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

/// Seconds after which a remembered stage is dropped.
const KEPT_SECONDS: f64 = 30.0 * 24.0 * 3600.0;

/// The last lasting stage of one note's agent.
#[derive(Clone, Debug, Serialize, Deserialize)]
struct Entry {
    phase: Phase,
    last_activity_at: Moment,
    #[serde(default)]
    run_token: String,
    #[serde(default)]
    kind: String,
    #[serde(default)]
    draft_text: String,
    #[serde(default)]
    saved_at: Option<Moment>,
}

impl Entry {
    /// Tell whether the stage is worth remembering.
    ///
    /// Parameters: self - entry.
    /// Returns: whether it lasts. A draft lasts only while it has text.
    fn lasts(&self) -> bool {
        match self.phase {
            Phase::Interrupted | Phase::Stopped | Phase::Transferred => true,
            Phase::Draft => !self.draft_text.trim().is_empty(),
            _ => false,
        }
    }

    /// Compare two entries without the time they were saved.
    ///
    /// Parameters: self - entry; other - entry.
    /// Returns: whether they say the same.
    fn matches(&self, other: &Self) -> bool {
        (self.phase, self.last_activity_at, &self.run_token, &self.kind, &self.draft_text)
            == (other.phase, other.last_activity_at, &other.run_token, &other.kind, &other.draft_text)
    }
}

/// Remembered stages by note, kept in a file.
#[derive(Debug)]
pub struct Memory {
    path: PathBuf,
    entries: BTreeMap<String, Entry>,
}

impl Memory {
    /// Read the remembered stages.
    ///
    /// Parameters: path - file; now - current moment.
    /// Returns: usable entries that are not too old.
    pub fn load(path: PathBuf, now: Moment) -> Self {
        trace!("Memory::load: path={}", path.display());
        let document: Value =
            std::fs::read(&path).ok().and_then(|text| serde_json::from_slice(&text).ok()).unwrap_or_default();
        let rows = document.get("by_note_id").and_then(Value::as_object).cloned().unwrap_or_default();
        let entries: BTreeMap<String, Entry> = rows
            .into_iter()
            .filter_map(|(note, row)| Some((note.trim().to_owned(), serde_json::from_value::<Entry>(row).ok()?)))
            .filter(|(note, entry)| !note.is_empty() && entry.lasts())
            .filter(|(_, entry)| now.since(entry.saved_at.unwrap_or(entry.last_activity_at)) <= KEPT_SECONDS)
            .collect();
        trace!("Memory::load: result={}", entries.len());
        Self { path, entries }
    }

    /// Remember lasting stages, then show them on notes without a terminal.
    ///
    /// Parameters: self - memory; statuses - current statuses, completed here; drafts - unsent text by note;
    ///     terminals - terminal of each note with one; now - current moment.
    /// Returns: nothing, or why the file could not be written.
    pub fn apply(
        &mut self,
        statuses: &mut BTreeMap<String, Status>,
        drafts: &BTreeMap<String, String>,
        terminals: &BTreeMap<String, String>,
        now: Moment,
    ) -> Result<(), String> {
        trace!("Memory::apply: statuses={} drafts={}", statuses.len(), drafts.len());
        let mut changed = false;
        for (note, status) in statuses.iter() {
            let draft = drafts.get(note).filter(|_| status.phase == Phase::Draft).cloned().unwrap_or_default();
            let entry = Entry {
                phase: status.phase,
                last_activity_at: status.last_activity_at,
                run_token: status.run_token.clone(),
                kind: status.kind.clone(),
                draft_text: draft,
                saved_at: Some(now),
            };
            if entry.lasts() {
                if !self.entries.get(note).is_some_and(|kept| kept.matches(&entry)) {
                    self.entries.insert(note.clone(), entry);
                    changed = true;
                }
            } else if terminals.contains_key(note) {
                changed |= self.entries.remove(note).is_some();
            }
        }
        self.entries.retain(|note, entry| {
            let Some(status) = statuses.get_mut(note).filter(|_| !terminals.contains_key(note)) else { return true };
            if !entry.run_token.is_empty() && !status.run_token.is_empty() && entry.run_token != status.run_token {
                changed = true;
                return false;
            }
            if status.phase != entry.phase {
                (status.phase, status.last_activity_at) = (entry.phase, entry.last_activity_at);
            }
            true
        });
        let result = if changed { self.save(now) } else { Ok(()) };
        trace!("Memory::apply: result={result:?}");
        result
    }

    /// Write the remembered stages with an atomic rename.
    ///
    /// Parameters: self - memory; now - current moment.
    /// Returns: nothing, or why the file could not be written.
    fn save(&self, now: Moment) -> Result<(), String> {
        trace!("Memory::save: entries={}", self.entries.len());
        let rows: Map<String, Value> =
            self.entries.iter().map(|(note, entry)| (note.clone(), json!(entry))).collect();
        let text = serde_json::to_string_pretty(&json!({"updated_at": now, "by_note_id": rows})).unwrap_or_default();
        let mut partial = self.path.clone().into_os_string();
        partial.push(".tmp");
        let written = std::fs::create_dir_all(self.path.parent().unwrap_or(Path::new("/")))
            .and_then(|()| std::fs::write(&partial, text))
            .and_then(|()| std::fs::rename(&partial, &self.path));
        let result = written.map_err(|error| format!("{}: {error}", self.path.display()));
        trace!("Memory::save: result={result:?}");
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build a status.
    ///
    /// Parameters: phase - its stage; token - its run; at - its latest activity.
    /// Returns: the status.
    fn status(phase: Phase, token: &str, at: Moment) -> Status {
        trace!("status: phase={phase:?} token={token}");
        let result = Status {
            phase,
            last_activity_at: at,
            run_token: token.to_owned(),
            kind: "claude".to_owned(),
            run_started_at: None,
            goal_active: false,
            last_worked_at: None,
            queued_reset_at: None,
            task_time_estimate_label: String::new(),
        };
        trace!("status: result={result:?}");
        result
    }

    /// Each stage is remembered, replayed or forgotten as it should be after a restart.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn replays_last_stages() {
        trace!("replays_last_stages: parameters=none");
        use Phase::{Attn, Done, Draft, Interrupted, Running, Stopped, Transferred};
        let now = Moment::parse("2026-01-02T03:04:05Z").unwrap();
        let later = Moment(now.0 + 6 * 3600 * 1_000_000);
        // Looks while the terminal lived, then what a dead run shows after the restart.
        let cases: [(&[(Phase, &str, &str)], (Phase, &str), Phase); 12] = [
            (&[(Interrupted, "a", "")], (Done, "a"), Interrupted),
            (&[(Stopped, "a", "")], (Done, "a"), Stopped),
            (&[(Transferred, "a", "")], (Done, "a"), Transferred),
            (&[(Draft, "a", "half written")], (Done, "a"), Draft),
            (&[(Draft, "a", "")], (Done, "a"), Done),
            (&[(Draft, "a", "typed"), (Draft, "a", "")], (Done, "a"), Done),
            (&[(Interrupted, "a", ""), (Running, "a", "")], (Done, "a"), Done),
            (&[(Attn, "a", "")], (Done, "a"), Done),
            (&[(Running, "a", "")], (Done, "a"), Done),
            (&[(Interrupted, "old", "")], (Done, "new"), Done),
            (&[(Interrupted, "", "")], (Done, "new"), Interrupted),
            (&[(Interrupted, "a", "")], (Done, ""), Interrupted),
        ];
        for (index, (looks, (phase, token), expected)) in cases.into_iter().enumerate() {
            let folder = tempfile::tempdir().unwrap();
            let file = folder.path().join("state/memory.json");
            let mut live = Memory::load(file.clone(), now);
            let terminals = BTreeMap::from([("n".to_owned(), "acc-a".to_owned())]);
            for (phase, token, draft) in looks {
                let mut statuses = BTreeMap::from([("n".to_owned(), status(*phase, token, now))]);
                let drafts = BTreeMap::from([("n".to_owned(), (*draft).to_owned())]);
                live.apply(&mut statuses, &drafts, &terminals, now).unwrap();
                assert_eq!(statuses["n"].phase, *phase, "a live terminal decides, case {index}");
            }
            let mut statuses = BTreeMap::from([("n".to_owned(), status(phase, token, later))]);
            Memory::load(file, later).apply(&mut statuses, &BTreeMap::new(), &BTreeMap::new(), later).unwrap();
            assert_eq!(statuses["n"].phase, expected, "case {index}");
            assert_eq!(statuses["n"].last_activity_at, if expected == Done { later } else { now }, "case {index}");
        }
        trace!("replays_last_stages: result=()");
    }

    /// Unusable, old and unrelated entries change nothing.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn ignores_unusable_entries() {
        trace!("ignores_unusable_entries: parameters=none");
        let now = Moment::parse("2026-03-02T00:00:00Z").unwrap();
        let folder = tempfile::tempdir().unwrap();
        let file = folder.path().join("memory.json");
        let entry = |phase: &str, day: &str| {
            json!({"by_note_id": {"n": {"phase": phase, "last_activity_at": format!("{day}T00:00:00+00:00"),
                "run_token": "a", "kind": "claude", "draft_text": "", "saved_at": format!("{day}T00:00:00+00:00")}}})
            .to_string()
        };
        for (text, expected) in [
            ("{not json".to_owned(), Phase::Done),
            ("[]".to_owned(), Phase::Done),
            (json!({"by_note_id": {"n": "nope"}}).to_string(), Phase::Done),
            (entry("RUNNING", "2026-03-01"), Phase::Done),
            (entry("DRAFT", "2026-03-01"), Phase::Done),
            (entry("STOPPED", "2026-01-01"), Phase::Done),
            (entry("STOPPED", "2026-03-01"), Phase::Stopped),
        ] {
            std::fs::write(&file, &text).unwrap();
            let mut statuses = BTreeMap::from([("n".to_owned(), status(Phase::Done, "a", now))]);
            Memory::load(file.clone(), now).apply(&mut statuses, &BTreeMap::new(), &BTreeMap::new(), now).unwrap();
            assert_eq!(statuses["n"].phase, expected, "{text}");
            let mut none = BTreeMap::new();
            Memory::load(file.clone(), now).apply(&mut none, &BTreeMap::new(), &BTreeMap::new(), now).unwrap();
            assert!(none.is_empty(), "memory never invents a run");
        }
        trace!("ignores_unusable_entries: result=()");
    }
}
