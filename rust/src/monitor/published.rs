//! Statuses that Agent Command Center publishes for every program.

use super::clock::Moment;
use super::row::Text;
use super::status::{Phase, Status};
use crate::trace;
use serde::Deserialize;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::Path;

/// Seconds after which a snapshot no longer counts, so a stopped publisher cannot freeze the notes.
const FRESH_SECONDS: f64 = 30.0;
/// Seconds to keep the last statuses while the publisher restarts.
const GRACE_SECONDS: f64 = 15.0;

/// Estimate of the time a task takes.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Estimate {
    status: Text,
    label: Text,
}

/// One published agent.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
struct Entry {
    note_id: Text,
    phase: Text,
    kind: Text,
    run_token: Text,
    tmux_name: Text,
    run_active: Text,
    goal_active: Value,
    last_activity_at: Text,
    last_worked_at: Text,
    run_started_at: Text,
    queued_reset_at: Text,
    task_time_estimate: Value,
}

impl Entry {
    /// Rank entries of the same note.
    ///
    /// Parameters: self - entry.
    /// Returns: a higher value for a running agent, then for one with a terminal.
    fn liveness(&self) -> (bool, bool) {
        let running = !self.run_active.0.is_empty() || self.phase.get().eq_ignore_ascii_case("RUNNING");
        (running, !self.tmux_name.get().is_empty())
    }

    /// Convert the entry.
    ///
    /// Parameters: self - entry; now - stands in for a missing activity time.
    /// Returns: the status, or nothing for an unknown stage.
    fn status(&self, now: Moment) -> Option<Status> {
        trace!("Entry::status: phase={} kind={}", self.phase.get(), self.kind.get());
        let mut phase: Phase = serde_json::from_value(Value::String(self.phase.get().to_uppercase())).ok()?;
        if !self.run_active.0.is_empty() && matches!(phase, Phase::Done | Phase::Draft) {
            phase = Phase::Running;
        }
        let estimate: Estimate = serde_json::from_value(self.task_time_estimate.clone()).unwrap_or_default();
        let known = matches!(estimate.status.0.as_str(), "estimated" | "learning" | "overrun");
        let label = if known { estimate.label.get().split_whitespace().collect::<Vec<_>>().join(" ") } else { String::new() };
        let result = Status {
            phase,
            last_activity_at: Moment::parse(self.last_activity_at.get()).unwrap_or(now),
            run_token: self.run_token.get().to_owned(),
            kind: self.kind.get().to_owned(),
            run_started_at: Moment::parse(self.run_started_at.get()),
            goal_active: self.goal_active == Value::Bool(true),
            last_worked_at: Moment::parse(self.last_worked_at.get()),
            queued_reset_at: Moment::parse(self.queued_reset_at.get()),
            task_time_estimate_label: label,
        };
        trace!("Entry::status: result={result:?}");
        Some(result)
    }
}

/// Read a published entry.
///
/// Parameters: value - decoded entry.
/// Returns: the entry, or nothing when it is not an object.
fn entry(value: &Value) -> Option<Entry> {
    value.is_object().then(|| serde_json::from_value(value.clone()).unwrap_or_default())
}

/// Read the published statuses.
///
/// Parameters: file - snapshot; now - current moment, or nothing to read the clock after the file.
/// Returns: statuses by note, none when the snapshot is missing or old.
pub fn read(file: &Path, now: Option<Moment>) -> BTreeMap<String, Status> {
    trace!("published::read: file={}", file.display());
    let snapshot: Value = std::fs::read(file).ok().and_then(|text| serde_json::from_slice(&text).ok()).unwrap_or_default();
    // A snapshot written while terminals were read must not look like the future.
    let now = now.unwrap_or_else(Moment::now);
    let updated = snapshot.get("updated_at").and_then(Value::as_str).and_then(Moment::parse);
    if !updated.is_some_and(|at| (0.0..=FRESH_SECONDS).contains(&now.since(at))) {
        trace!("published::read: result=old");
        return BTreeMap::new();
    }
    let result = statuses(&snapshot, now);
    trace!("published::read: result={}", result.len());
    result
}

/// Convert a snapshot to one status per note.
///
/// `by_note_id` is the usual view. `entries` can replace an idle row when the
/// same note also has a running agent.
///
/// Parameters: snapshot - decoded snapshot; now - current moment.
/// Returns: statuses by note.
pub fn statuses(snapshot: &Value, now: Moment) -> BTreeMap<String, Status> {
    trace!("published::statuses: now={now:?}");
    let named = snapshot.get("by_note_id").and_then(Value::as_object).into_iter().flatten();
    let mut rows: HashMap<String, Entry> = named
        .filter_map(|(note, value)| Some((note.trim().to_owned(), entry(value)?)))
        .filter(|(note, _)| !note.is_empty())
        .collect();
    let entries = snapshot.get("entries").and_then(Value::as_array).into_iter().flatten();
    for row in entries.filter_map(entry).filter(|row| !row.note_id.get().is_empty()) {
        let note = row.note_id.get().to_owned();
        if rows.get(&note).is_none_or(|kept| row.liveness() > kept.liveness()) {
            rows.insert(note, row);
        }
    }
    let result: BTreeMap<String, Status> =
        rows.into_iter().filter_map(|(note, row)| Some((note, row.status(now)?))).collect();
    trace!("published::statuses: result={}", result.len());
    result
}

/// Lay published statuses over the ones found here.
///
/// A published status without a start has no running clock, and none is made
/// up. Other notes of a published session are done.
///
/// Parameters: local - statuses found here; published - statuses read; terminals - terminal of each note.
/// Returns: the statuses to show.
pub fn merge(
    mut local: BTreeMap<String, Status>,
    published: &BTreeMap<String, Status>,
    terminals: &BTreeMap<String, String>,
) -> BTreeMap<String, Status> {
    trace!("published::merge: local={} published={}", local.len(), published.len());
    let owned: BTreeSet<&String> = published.keys().filter_map(|note| terminals.get(note)).collect();
    for (note, status) in &mut local {
        let alias = terminals.get(note).is_some_and(|name| owned.contains(name));
        if alias && !published.contains_key(note) && status.phase != Phase::Done {
            (status.phase, status.run_started_at, status.goal_active) = (Phase::Done, None, false);
        }
    }
    for (note, status) in published {
        let goal = status.goal_active || local.get(note).is_some_and(|status| status.goal_active);
        local.insert(note.clone(), Status { goal_active: goal, ..status.clone() });
    }
    trace!("published::merge: result={}", local.len());
    local
}

/// Keeps published statuses through a short gap.
#[derive(Debug, Default)]
pub struct Grace {
    last: Option<(Moment, BTreeMap<String, Status>)>,
}

impl Grace {
    /// Replace a missing publication by the last one.
    ///
    /// Parameters: self - last publication; read - statuses read now; now - current moment.
    /// Returns: the statuses to use.
    pub fn bridge(&mut self, read: BTreeMap<String, Status>, now: Moment) -> BTreeMap<String, Status> {
        trace!("Grace::bridge: read={}", read.len());
        let result = if read.is_empty() {
            let kept = self.last.as_ref().filter(|(at, _)| (0.0..=GRACE_SECONDS).contains(&now.since(*at)));
            kept.map(|(_, statuses)| statuses.clone()).unwrap_or_default()
        } else {
            self.last = Some((now, read.clone()));
            read
        };
        trace!("Grace::bridge: result={}", result.len());
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Published stages win, and one terminal's clock belongs to one note.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn merges_published_statuses() {
        trace!("merges_published_statuses: parameters=none");
        let now = Moment::parse("2026-01-02T03:04:05Z").unwrap();
        let begun = Moment(now.0 - 60_000_000);
        let make = |rows: &[(&str, Phase, Option<Moment>, bool)]| -> BTreeMap<String, Status> {
            let build = |phase, run_started_at, goal_active| Status {
                phase,
                run_started_at,
                goal_active,
                last_activity_at: now,
                run_token: String::new(),
                kind: String::new(),
                last_worked_at: None,
                queued_reset_at: None,
                task_time_estimate_label: String::new(),
            };
            rows.iter().map(|(note, phase, start, goal)| ((*note).to_owned(), build(*phase, *start, *goal))).collect()
        };
        let local = make(&[
            ("owner", Phase::Done, None, true),
            ("alias", Phase::Running, Some(begun), true),
            ("draft-alias", Phase::Draft, None, false),
            ("separate", Phase::Running, Some(begun), false),
            ("guessed", Phase::Running, Some(begun), false),
        ]);
        let published = make(&[
            ("owner", Phase::Running, Some(begun), false),
            ("guessed", Phase::Running, None, false),
            ("remote", Phase::Attn, None, true),
        ]);
        let terminals = [("owner", "a"), ("alias", "a"), ("draft-alias", "a"), ("separate", "b"), ("guessed", "c")]
            .map(|(note, name)| (note.to_owned(), name.to_owned()));
        let merged = merge(local, &published, &BTreeMap::from(terminals));
        let found: Vec<_> =
            merged.iter().map(|(note, row)| (note.as_str(), row.phase, row.run_started_at, row.goal_active)).collect();
        assert_eq!(
            found,
            [
                ("alias", Phase::Done, None, false),
                ("draft-alias", Phase::Done, None, false),
                ("guessed", Phase::Running, None, false),
                ("owner", Phase::Running, Some(begun), true),
                ("remote", Phase::Attn, None, true),
                ("separate", Phase::Running, Some(begun), false),
            ]
        );
        trace!("merges_published_statuses: result=()");
    }
}
