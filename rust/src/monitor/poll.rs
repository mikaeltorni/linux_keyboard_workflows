//! One look at every agent, and what must be remembered until the next.

use super::attention::Attention;
use super::clock::Moment;
use super::links::{self, Links, Seen};
use super::memory::Memory;
use super::probe::{self, Given, Open, Screens};
use super::published::{self, Grace};
use super::registry::Note;
use super::status::{self, Observed, Status};
use super::{Records, source};
use crate::panes::{facts, model};
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};

/// Settings of a monitor.
#[derive(Debug, Deserialize)]
pub struct Settings {
    /// Tracker state folder.
    folder: PathBuf,
    /// Announcement logs that may exist.
    logs: Vec<PathBuf>,
    /// File that keeps lasting stages.
    memory: PathBuf,
    attention_seconds: f64,
    inactive_seconds: f64,
    idle_seconds: f64,
}

/// A request to look once.
#[derive(Debug, Deserialize)]
pub struct PollRequest {
    monitor: u64,
    /// Whether to read the terminals again.
    refresh: bool,
    #[serde(default)]
    notes: Vec<Note>,
    /// Current moment, or nothing for the clock.
    #[serde(default)]
    now: Option<Moment>,
    #[serde(default)]
    terminals: Option<Given>,
    #[serde(default)]
    records: Records,
}

/// When a terminal last showed new agent output.
#[derive(Debug, Default)]
struct Activity {
    fingerprint: String,
    wrote: Option<Moment>,
}

/// Everything one look found.
#[derive(Debug, Serialize)]
pub struct Report {
    statuses: BTreeMap<String, Status>,
    links: Links,
    live: BTreeSet<String>,
    /// Versions of the records, which change with the files.
    versions: [u64; 2],
    /// Whether the terminals were read again.
    refreshed: bool,
    writes: BTreeMap<String, Moment>,
    /// Terminals with recent agent output.
    working: BTreeSet<String>,
    titles: Option<HashMap<String, String>>,
    /// Model to restart each terminal with.
    models: BTreeMap<String, String>,
    /// Model to show on each note.
    note_models: BTreeMap<String, String>,
    /// Why lasting stages could not be saved.
    problem: Option<String>,
}

/// Follows all agents between looks.
#[derive(Debug)]
struct Monitor {
    settings: Settings,
    attention: Attention,
    memory: Memory,
    grace: Grace,
    live: BTreeSet<String>,
    screens: Screens,
    activity: HashMap<String, Activity>,
    models: BTreeMap<String, model::Observed>,
    shown: BTreeMap<String, String>,
}

/// Monitors in use, by number.
fn monitors() -> &'static Mutex<HashMap<u64, Arc<Mutex<Monitor>>>> {
    static ALL: OnceLock<Mutex<HashMap<u64, Arc<Mutex<Monitor>>>>> = OnceLock::new();
    ALL.get_or_init(Mutex::default)
}

impl Settings {
    /// Start a monitor.
    ///
    /// Parameters: self - settings.
    /// Returns: the number that later requests name.
    pub fn open(self) -> u64 {
        static NEXT: AtomicU64 = AtomicU64::new(1);
        trace!("Settings::open: folder={}", self.folder.display());
        let monitor = Monitor {
            attention: Attention::new(self.logs.clone(), self.folder.join("attention_pulses.json")),
            memory: Memory::load(self.memory.clone(), Moment::now()),
            settings: self,
            grace: Grace::default(),
            live: BTreeSet::new(),
            screens: Screens::default(),
            activity: HashMap::new(),
            models: BTreeMap::new(),
            shown: BTreeMap::new(),
        };
        let number = NEXT.fetch_add(1, Ordering::Relaxed);
        monitors().lock().unwrap_or_else(|error| error.into_inner()).insert(number, Arc::new(Mutex::new(monitor)));
        trace!("Settings::open: result={number}");
        number
    }
}

impl PollRequest {
    /// Look at every agent once.
    ///
    /// Parameters: self - request.
    /// Returns: what was found, or that the monitor is unknown.
    pub fn answer(self) -> Result<Report, String> {
        trace!("PollRequest::answer: monitor={} refresh={}", self.monitor, self.refresh);
        let all = monitors().lock().unwrap_or_else(|error| error.into_inner());
        let monitor = all.get(&self.monitor).cloned().ok_or("unknown monitor")?;
        drop(all);
        let result = monitor.lock().unwrap_or_else(|error| error.into_inner()).look(self);
        trace!("PollRequest::answer: result={}", result.statuses.len());
        Ok(result)
    }
}

impl Monitor {
    /// Look at every agent once.
    ///
    /// Parameters: self - state between looks; request - what to look at.
    /// Returns: what was found.
    fn look(&mut self, request: PollRequest) -> Report {
        trace!("Monitor::look: notes={}", request.notes.len());
        let now = request.now.unwrap_or_else(Moment::now);
        let folder = self.settings.folder.clone();
        let agents = source::given_or(request.records.agents, || source::agents(&folder));
        let saved = source::given_or(request.records.registry, || source::sessions(&folder));
        let open = request.terminals.as_ref().map_or_else(probe::open, Given::open);
        let refreshed = self.refresh(&open, request.terminals.as_ref(), request.refresh, now);
        let writes: BTreeMap<String, Moment> =
            self.activity.iter().filter_map(|(name, seen)| Some((name.clone(), seen.wrote?))).collect();
        let live: HashMap<_, _> = open.iter().filter_map(|(name, start)| Some((name.clone(), (*start)?))).collect();
        let seen = Seen {
            notes: request.notes,
            live: self.live.iter().cloned().collect(),
            titles: self.screens.titles.clone(),
            shown: std::mem::take(&mut self.shown),
        };
        let links = links::find(&agents.rows, &saved.rows, &seen);
        self.shown = links.titles.clone();
        let observed = Observed {
            notes: seen.notes,
            live: seen.live,
            writes: writes.clone().into_iter().collect(),
            starts: live,
            panes: self.screens.text.clone(),
            attention: BTreeSet::new(),
            pulses: self.attention.follow(&agents.rows, now, self.settings.attention_seconds),
            inactive_seconds: Some(self.settings.inactive_seconds),
            idle_seconds: self.settings.idle_seconds,
            now,
        };
        let local = status::statuses(&agents.rows, &saved.rows, &observed);
        let published = published::read(&folder.join("agent_status_snapshot.json"), request.now);
        let published = self.grace.bridge(published, now);
        let mut statuses = published::merge(local, &published, &links.terminals);
        let problem = self.memory.apply(&mut statuses, &self.drafts(&links), &links.terminals, now).err();
        let idle = self.settings.idle_seconds;
        let working = writes.iter().filter(|(_, wrote)| idle > 0.0 && now.since(**wrote) <= idle);
        let result = Report {
            statuses,
            live: self.live.clone(),
            versions: [agents.version, saved.version],
            refreshed,
            working: working.map(|(name, _)| name.clone()).collect(),
            writes,
            titles: self.screens.titles.clone(),
            models: self.models.iter().map(|(name, model)| (name.clone(), model.launch_model.clone())).collect(),
            note_models: self.note_models(&links),
            links,
            problem,
        };
        trace!("Monitor::look: result={}", result.statuses.len());
        result
    }

    /// Read the terminals when asked to, or when one opened or closed.
    ///
    /// Parameters: self - state, updated here; open - running terminals; given - screens from the caller;
    ///     asked - whether to read in any case; now - moment for new output.
    /// Returns: whether the terminals were read.
    fn refresh(&mut self, open: &Open, given: Option<&Given>, asked: bool, now: Moment) -> bool {
        trace!("Monitor::refresh: open={} asked={asked}", open.len());
        let live: BTreeSet<String> = open.keys().cloned().collect();
        let result = asked || live != self.live;
        if result {
            self.live = live;
            self.screens = given.map_or_else(|| probe::screens(open), Given::screens);
            self.screens.text.retain(|name, _| self.live.contains(name));
            self.activity.retain(|name, _| self.live.contains(name));
            self.models.clear();
            for (name, text) in &self.screens.text {
                let fingerprint = facts::remembered(text).fingerprint.clone();
                let seen = self.activity.entry(name.clone()).or_default();
                // The first look only records what is there.
                if !seen.fingerprint.is_empty() && seen.fingerprint != fingerprint {
                    seen.wrote = Some(now);
                }
                seen.fingerprint = fingerprint;
                if let Some(found) = program(name).and_then(|kind| model::observe(kind, text)) {
                    self.models.insert(name.clone(), found);
                }
            }
        }
        trace!("Monitor::refresh: result={result}");
        result
    }

    /// Collect unsent text by note.
    ///
    /// Parameters: self - state; links - terminals of the notes.
    /// Returns: drafts that are not empty.
    fn drafts(&self, links: &Links) -> BTreeMap<String, String> {
        trace!("Monitor::drafts: terminals={}", links.terminals.len());
        let shown = links.terminals.iter().filter_map(|(note, name)| Some((note, self.screens.text.get(name)?)));
        let drafts = shown.map(|(note, text)| (note.clone(), facts::remembered(text).draft.clone()));
        let result: BTreeMap<String, String> = drafts.filter(|(_, draft)| !draft.is_empty()).collect();
        trace!("Monitor::drafts: result={}", result.len());
        result
    }

    /// List the model each note shows.
    ///
    /// Parameters: self - state; links - terminals of the notes.
    /// Returns: short model names. Sessions that were only recovered by title give none.
    fn note_models(&self, links: &Links) -> BTreeMap<String, String> {
        trace!("Monitor::note_models: models={}", self.models.len());
        let recovered: BTreeSet<&String> = links.recovered.keys().filter_map(|note| links.terminals.get(note)).collect();
        let own = links.terminals.iter().filter(|(_, name)| !recovered.contains(name));
        let result: BTreeMap<String, String> =
            own.filter_map(|(note, name)| Some((note.clone(), self.models.get(name)?.note_model.clone()))).collect();
        trace!("Monitor::note_models: result={}", result.len());
        result
    }
}

/// Read the agent program from a terminal name.
///
/// Parameters: name - `acc-<program>-<id>`.
/// Returns: the program, or nothing for another form.
fn program(name: &str) -> Option<&str> {
    let mut parts = name.splitn(3, '-');
    let result = match (parts.next(), parts.next(), parts.next()) {
        (Some("acc"), Some(kind), Some(id)) if !kind.is_empty() && !id.is_empty() => Some(kind),
        _ => None,
    };
    trace!("poll::program: name={name} result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Only terminals started by Agent Command Center name a program.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_program_names() {
        trace!("reads_program_names: parameters=none");
        let names = ["acc-codex-demo", "acc-openrouter-a-b", "acc-opencode-demo", "phrase_automation", "acc-codex"];
        assert_eq!(names.map(program), [Some("codex"), Some("openrouter"), Some("opencode"), None, None]);
        trace!("reads_program_names: result=()");
    }
}
