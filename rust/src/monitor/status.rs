//! What each note's agent is doing.

use super::clock::Moment;
use super::handoff;
use super::paths::Paths;
use super::registry::{self, Live, Note};
use super::row::Row;
use super::terminal;
use crate::panes::facts::{self, Facts};
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// Seconds after its terminal opens during which a silent agent is still starting.
const STARTUP_SECONDS: f64 = 15.0;

/// Stage of an agent run.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "UPPERCASE")]
pub enum Phase {
    Running,
    Attn,
    Done,
    Draft,
    Stopped,
    Rate,
    Interrupted,
    Transferred,
}

/// Stage and timing of one note's agent.
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Status {
    pub phase: Phase,
    pub last_activity_at: Moment,
    pub run_token: String,
    pub kind: String,
    pub run_started_at: Option<Moment>,
    pub goal_active: bool,
    pub last_worked_at: Option<Moment>,
    pub queued_reset_at: Option<Moment>,
    pub task_time_estimate_label: String,
}

/// What was observed around the saved records.
#[derive(Clone, Debug, Deserialize)]
#[serde(default)]
pub struct Observed {
    pub notes: Vec<Note>,
    pub live: Live,
    pub writes: HashMap<String, Moment>,
    pub starts: HashMap<String, Moment>,
    pub panes: HashMap<String, String>,
    /// Notes that wait for the user without a known moment.
    pub attention: BTreeSet<String>,
    pub pulses: HashMap<String, Moment>,
    /// Seconds before a silent terminal without a turn counts as done.
    pub inactive_seconds: Option<f64>,
    pub idle_seconds: f64,
    pub now: Moment,
}

impl Default for Observed {
    /// Observe nothing now.
    ///
    /// Parameters: none.
    /// Returns: the empty observation.
    fn default() -> Self {
        trace!("Observed::default: parameters=none");
        let result = Self {
            notes: Vec::new(),
            live: Live::new(),
            writes: HashMap::new(),
            starts: HashMap::new(),
            panes: HashMap::new(),
            attention: BTreeSet::new(),
            pulses: HashMap::new(),
            inactive_seconds: None,
            idle_seconds: 0.75,
            now: Moment::now(),
        };
        trace!("Observed::default: result={:?}", result.now);
        result
    }
}

/// One agent run and what its terminal shows.
struct Run<'a> {
    note: &'a str,
    row: &'a Row,
    session: String,
    alive: bool,
    active: bool,
    wrote: Option<Moment>,
    token: &'a str,
}

/// Describe the agent of every note that has one.
///
/// Parameters: agents - tracked agents; saved - saved sessions; seen - current observations.
/// Returns: statuses by note.
pub fn statuses(agents: &[Row], saved: &[Row], seen: &Observed) -> BTreeMap<String, Status> {
    trace!("status::statuses: agents={} saved={}", agents.len(), saved.len());
    let paths = Paths::default();
    let selected = registry::select_direct(saved, agents, &seen.live).selected;
    let terminals = terminals(&selected);
    let claims = handoff::claims(agents, &seen.notes, &seen.live, &terminals, &paths);
    let open: Vec<&Row> = saved.iter().filter(|row| seen.live.contains(row.tmux_name.get())).collect();
    let tracked = |note, row: &'_ Row, alive| {
        let session = terminal::of_agent(row, &open, &seen.live, &terminals, &paths).unwrap_or_default();
        let wrote = seen.writes.get(&session).copied();
        (note, session, alive, wrote)
    };
    let mut result = BTreeMap::new();
    for (note, row) in registry::linked_agents(agents, &selected) {
        let alive = terminal::is_alive(row, &seen.live, &terminals);
        let (note, session, alive, wrote) = tracked(note, row, alive);
        let run = Run { note: &note, row, session, alive, active: row.is_active(), wrote, token: row.token.or(&row.queue_id) };
        let status = describe(&run, seen);
        result.insert(note, status);
    }
    for (note, row) in &selected {
        if result.contains_key(note) {
            continue;
        }
        let session = row.tmux_name.get().to_owned();
        let alive = seen.live.contains(&session);
        let wrote = seen.writes.get(&session).copied().filter(|_| alive);
        let run = Run { note, row, session, alive, active: false, wrote, token: row.id.get() };
        result.insert(note.clone(), describe(&run, seen));
    }
    for (note, row) in claims.matched {
        if !result.contains_key(&note) {
            let (note, session, alive, wrote) = tracked(note, row, true);
            let run = Run { note: &note, row, session, alive, active: row.is_active(), wrote, token: row.token.or(&row.queue_id) };
            let status = describe(&run, seen);
            result.insert(note, status);
        }
    }
    trace!("status::statuses: result={}", result.len());
    result
}

/// List the terminal of each note's chosen session.
///
/// Parameters: selected - sessions by note.
/// Returns: terminal names by note, without sessions that never had one.
pub fn terminals(selected: &BTreeMap<String, &Row>) -> BTreeMap<String, String> {
    trace!("status::terminals: selected={}", selected.len());
    let named = selected.iter().filter(|(_, row)| !row.tmux_name.get().is_empty());
    let result: BTreeMap<String, String> =
        named.map(|(note, row)| (note.clone(), row.tmux_name.get().to_owned())).collect();
    trace!("status::terminals: result={}", result.len());
    result
}

/// Describe one run.
///
/// Parameters: run - the run; seen - current observations.
/// Returns: its status.
fn describe(run: &Run, seen: &Observed) -> Status {
    trace!("status::describe: note={} session={}", run.note, run.session);
    let row = run.row;
    let recorded = [&row.active_started_at, &row.ended_at, &row.started_at, &row.last_opened_at];
    let recorded = recorded.into_iter().filter_map(|text| Moment::parse(text.get()));
    let last = recorded.chain(run.wrote).max().unwrap_or(seen.now);
    let pane = seen.panes.get(&run.session).map_or("", String::as_str);
    let shown = facts::remembered(pane);
    let timed = row.is_active() && seen.live.contains(&run.session);
    let result = Status {
        phase: phase(run, last, pane, &shown, seen),
        last_activity_at: last,
        run_token: run.token.to_owned(),
        kind: row.kind.get().to_owned(),
        run_started_at: Moment::parse(row.active_started_at.get()).filter(|_| timed),
        goal_active: shown.goal,
        last_worked_at: None,
        queued_reset_at: None,
        task_time_estimate_label: String::new(),
    };
    trace!("status::describe: result={result:?}");
    result
}

/// Decide the stage of one run.
///
/// Ended runs are done. A block comes next, then an unanswered question, then
/// fresh activity. After that the input box decides, because typing a draft is
/// not agent work.
///
/// Parameters: run - the run; last - its newest activity; pane - its terminal text;
///     shown - what that text says; seen - current observations.
/// Returns: the stage to show.
fn phase(run: &Run, last: Moment, pane: &str, shown: &Facts, seen: &Observed) -> Phase {
    trace!("status::phase: note={} last={last:?}", run.note);
    let idle = seen.now.since(last).max(0.0);
    let pulse = seen.pulses.get(run.note);
    let asked = pulse.is_some() || seen.attention.contains(run.note);
    let answered = pulse.is_some_and(|pulse| run.wrote.is_some_and(|wrote| wrote > *pulse));
    let age = seen.starts.get(&run.session).map(|start| seen.now.since(*start));
    let starting = !shown.output && age.is_some_and(|age| (0.0..=STARTUP_SECONDS).contains(&age));
    let has_draft = !shown.draft.is_empty();
    let result = if !run.alive {
        Phase::Done
    } else if let Some(blocked) = blocked(run.row, pane, shown) {
        blocked
    } else if asked && !answered {
        Phase::Attn
    } else if starting && !has_draft {
        Phase::Done
    } else if idle <= seen.idle_seconds {
        Phase::Running
    } else if has_draft {
        Phase::Draft
    } else if shown.text_box {
        Phase::Done
    } else if run.active {
        // A silent turn is thinking, unless it never wrote anything.
        if run.wrote.is_some() { Phase::Running } else { Phase::Done }
    } else if seen.inactive_seconds.is_some_and(|limit| limit.max(0.0) <= idle) {
        Phase::Done
    } else {
        Phase::Running
    };
    trace!("status::phase: result={result:?}");
    result
}

/// Find what blocks a run, unless a newer turn has started since.
///
/// Parameters: row - agent record; pane - terminal text; shown - what that text says.
/// Returns: the blocking stage, or nothing.
fn blocked(row: &Row, pane: &str, shown: &Facts) -> Option<Phase> {
    let recorded = row.run_phase.get().to_uppercase();
    let interrupted = Moment::parse(row.interrupted_at.or(&row.stopped_at));
    let resumed = interrupted.is_some_and(|at| Moment::parse(row.active_started_at.get()).is_some_and(|start| start > at));
    let was_interrupted = Moment::parse(row.native_interrupted_at.get()).is_some()
        || shown.interrupted.is_some()
        || (recorded == "INTERRUPTED" && pane.is_empty());
    let result = if !resumed && was_interrupted {
        Some(Phase::Interrupted)
    } else if recorded == "STOPPED" || shown.stopped.is_some() {
        Some(Phase::Stopped)
    } else {
        None
    };
    trace!("status::blocked: result={result:?}");
    result
}
