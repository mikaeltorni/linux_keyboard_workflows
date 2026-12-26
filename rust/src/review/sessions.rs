//! Lists the agent sessions that can be reviewed and matches them to titles.
use super::position::{count, is_blank, text};
use crate::notes::title;
use crate::trace;
use caseless::default_case_fold_str;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{HashMap, HashSet};

/// What Agent Command Center knows about its sessions.
#[derive(Deserialize)]
pub struct Tracker {
    /// Rows of running agents.
    agents: Vec<Value>,
    /// Records of started sessions.
    registry: Vec<Value>,
    /// Names of open tmux sessions.
    tmux_sessions: HashSet<String>,
    /// In Progress notes.
    note_ids: HashSet<String>,
    /// Window titles by tmux session.
    titles: HashMap<String, String>,
    /// Sessions by note, as found by the monitor.
    note_sessions: serde_json::Map<String, Value>,
}

/// One session to review.
#[derive(Debug, Serialize)]
pub struct Session {
    token: String,
    tmux_name: String,
    note_id: String,
    source_project_path: String,
    project_name: String,
    kind: String,
    instance_number: i64,
    task_description: String,
}

/// A session and the agent row that finds its checkout.
#[derive(Serialize)]
pub struct Row {
    session: Session,
    agent: Value,
}

/// A session to compare with a title.
#[derive(Debug, Deserialize)]
pub struct Candidate {
    task: String,
    project: String,
    path: String,
    /// Note, or the session itself when it has none.
    owner: String,
}

/// A window title and the sessions it may belong to.
#[derive(Debug, Deserialize)]
pub struct Titled {
    sessions: Vec<Candidate>,
    title: String,
}

/// A window title and the notes it may belong to.
#[derive(Debug, Deserialize)]
pub struct Notes {
    /// Identifier and saved title of each note.
    notes: Vec<(String, Option<String>)>,
    title: String,
}

/// Read a field as text.
///
/// Parameters: row - JSON object; name - field.
/// Returns: the text, or an empty text when the field is missing or empty.
pub fn field(row: &Value, name: &str) -> String {
    trace!("sessions::field: row=private name={name}");
    let value = row.get(name).filter(|value| !is_blank(value));
    let result = match value {
        Some(Value::String(words)) => words.clone(),
        Some(value) => text(value).unwrap_or_default(),
        None => String::new(),
    };
    trace!("sessions::field: result=private");
    result
}

/// Read a field without outer spaces.
///
/// Parameters: row - JSON object; name - field.
/// Returns: the text.
fn word(row: &Value, name: &str) -> String {
    trace!("sessions::word: row=private name={name}");
    let result = field(row, name).trim().to_owned();
    trace!("sessions::word: result=private");
    result
}

/// Read the folder an agent started in.
///
/// Parameters: agent - tracker row.
/// Returns: the folder text.
fn start_folder(agent: &Value) -> String {
    trace!("sessions::start_folder: agent=private");
    let name = if field(agent, "project_path").is_empty() { "cwd" } else { "project_path" };
    let result = word(agent, name);
    trace!("sessions::start_folder: result={result}");
    result
}

/// Find the open session that an agent runs in.
///
/// Parameters: agent - tracker row; tracker - registry and open sessions.
/// Returns: the record when exactly one fits.
fn launch_of<'a>(agent: &Value, tracker: &'a Tracker) -> Option<&'a Value> {
    trace!("sessions::launch_of: agent=private");
    let (kind, folder, feature) = (word(agent, "kind"), start_folder(agent), word(agent, "feature_key"));
    let open = tracker.registry.iter().filter(|entry| {
        tracker.tmux_sessions.contains(&word(entry, "tmux_name"))
            && word(entry, "kind") == kind
            && word(entry, "project_path") == folder
    });
    let (mut exact, mut older) = (Vec::new(), Vec::new());
    for entry in open {
        let named = entry.get("launch_env").map(|env| word(env, "ACC_FEATURE_KEY")).unwrap_or_default();
        if feature.is_empty() || named.is_empty() {
            older.push(entry);
        } else if feature == named {
            exact.push(entry);
        }
    }
    // Records without a feature are used only when none has this one.
    let fitting = if exact.is_empty() { older } else { exact };
    let result = if let [only] = fitting[..] { Some(only) } else { None };
    trace!("sessions::launch_of: result={}", result.is_some());
    result
}

/// Find the note of each open session that the monitor could match.
///
/// Parameters: tracker - registry, notes and open sessions.
/// Returns: notes by session, without sessions that have several.
fn noted(tracker: &Tracker) -> HashMap<String, String> {
    trace!("sessions::noted: tracker=private");
    let mut claims: HashMap<String, Vec<&String>> = HashMap::new();
    for (note, session) in &tracker.note_sessions {
        if tracker.note_ids.contains(note) && !is_blank(session) {
            claims.entry(text(session).unwrap_or_default()).or_default().push(note);
        }
    }
    let result: HashMap<_, _> = claims
        .into_iter()
        .filter_map(|(session, notes)| {
            let mut launches = tracker.registry.iter().filter(|entry| word(entry, "id") == session);
            match (&notes[..], launches.next(), launches.next()) {
                ([note], Some(launch), None) if tracker.tmux_sessions.contains(&word(launch, "tmux_name")) => {
                    Some((session, (*note).clone()))
                }
                _ => None,
            }
        })
        .collect();
    trace!("sessions::noted: result={}", result.len());
    result
}

/// Combine an agent and its session record.
///
/// Parameters: agent - tracker row; launch - session record; note - note identifier; titles - window titles.
/// Returns: the session to review.
fn row(agent: &Value, launch: &Value, note: String, titles: &HashMap<String, String>) -> Row {
    trace!("sessions::row: agent=private launch=private note={note}");
    let first = |values: [String; 3]| values.into_iter().find(|value| !value.is_empty()).unwrap_or_default();
    let folder = start_folder(agent);
    let last = folder.rsplit('/').next().unwrap_or_default().to_owned();
    let env = launch.get("launch_env").unwrap_or(&Value::Null);
    let label = if field(agent, "task_description").is_empty() { "label" } else { "task_description" };
    let kind = if field(agent, "kind").is_empty() { "agent".into() } else { word(agent, "kind") };
    let session = Session {
        token: word(agent, "token"),
        tmux_name: word(launch, "tmux_name"),
        note_id: note,
        project_name: first([word(agent, "project_name"), last, String::new()]),
        source_project_path: folder,
        kind,
        instance_number: agent.get("instance_number").and_then(count).unwrap_or(1).max(1),
        task_description: first([word(launch, "summary"), word(agent, label), String::new()]),
    };
    let mut agent = agent.clone();
    let either = |name: &str, other: &Value, key: &str| Value::from(first([field(other, key), field(&agent, name), String::new()]));
    let changes = [
        ("review_window_title", Value::from(titles.get(&field(launch, "tmux_name")).cloned().unwrap_or_default())),
        ("runtime_session_id", either("runtime_session_id", launch, "runtime_session_id")),
        ("codex_home", either("codex_home", env, "CODEX_HOME")),
    ];
    for (name, value) in changes {
        agent[name] = value;
    }
    trace!("sessions::row: result={session:?}");
    Row { session, agent }
}

/// List the sessions that can be reviewed.
///
/// Parameters: tracker - agents, session records, notes and titles.
/// Returns: sessions by project, number and token.
pub fn list(tracker: &Tracker) -> Vec<Row> {
    trace!("sessions::list: agents={} registry={}", tracker.agents.len(), tracker.registry.len());
    let notes = noted(tracker);
    let mut result = Vec::new();
    let (mut shown, mut seen) = (HashSet::new(), HashSet::new());
    let is_scanned = |agent: &&Value| agent.get("discovered") == Some(&Value::Bool(true));
    let (scanned, tracked): (Vec<_>, Vec<_>) = tracker.agents.iter().partition(is_scanned);
    for agent in tracked.iter().chain(&scanned) {
        if start_folder(agent).is_empty() || word(agent, "token").is_empty() {
            continue;
        }
        let Some(launch) = launch_of(agent, tracker) else { continue };
        let id = word(launch, "id");
        // A restarted tracker can lose the note that its session record keeps.
        let env = launch.get("launch_env").unwrap_or(&Value::Null);
        let note = [word(agent, "phrase_automation_note_id"), word(env, "KBW_IN_PROGRESS_NOTE_ID")]
            .into_iter()
            .find(|note| !note.is_empty())
            .or_else(|| notes.get(&id).cloned())
            .unwrap_or_default();
        let is_active = agent.get("active_turn").is_some_and(|turn| !is_blank(turn));
        if !is_active && !note.is_empty() && !tracker.note_ids.contains(&note) {
            continue;
        }
        let process = agent.get("pid").and_then(Value::as_i64).filter(|pid| *pid > 0);
        let feature = word(agent, "feature_key");
        if let Some(process) = process.filter(|_| !id.is_empty() && !feature.is_empty()) {
            let key = (id.clone(), field(launch, "tmux_name"), feature, process, note.clone());
            if !is_scanned(agent) {
                seen.insert(key);
            } else if seen.contains(&key) {
                continue;
            }
        }
        result.push(row(agent, launch, note, &tracker.titles));
        shown.insert(id);
    }
    // A window can stay open after its tracker row is gone.
    for launch in &tracker.registry {
        let id = word(launch, "id");
        let Some(note) = notes.get(&id).filter(|_| !shown.contains(&id)) else { continue };
        let folder = word(launch, "project_path");
        if !folder.is_empty() {
            let agent = serde_json::json!({
                "token": format!("registry-{id}"),
                "kind": if field(launch, "kind").is_empty() { "agent".into() } else { field(launch, "kind") },
                "project_path": folder,
                "project_name": launch.get("project_name"),
                "instance_number": launch.get("instance_number"),
            });
            result.push(row(&agent, launch, note.clone(), &tracker.titles));
        }
    }
    result.sort_by_cached_key(|row| {
        let session = &row.session;
        (default_case_fold_str(&session.project_name), session.instance_number, session.token.clone())
    });
    trace!("sessions::list: result={}", result.len());
    result
}

/// Put text on one line and ignore letter case.
///
/// Parameters: text - any text.
/// Returns: the comparable text.
fn plain(text: &str) -> String {
    trace!("sessions::plain: text={text:?}");
    let result = default_case_fold_str(&text.split_whitespace().collect::<Vec<_>>().join(" "));
    trace!("sessions::plain: result={result:?}");
    result
}

/// Read the task from an agent's window title.
///
/// Parameters: text - title from `plain`.
/// Returns: the task, or the whole text for other titles.
fn summary(text: &str) -> String {
    trace!("sessions::summary: text={text:?}");
    let result = title::split(text).map_or_else(|| text.to_owned(), |title| title.summary);
    trace!("sessions::summary: result={result:?}");
    result
}

/// Decide whether one text contains the other.
///
/// Parameters: left, right - comparable texts.
/// Returns: whether they overlap.
fn overlaps(left: &str, right: &str) -> bool {
    trace!("sessions::overlaps: left={left:?} right={right:?}");
    let result = left.contains(right) || right.contains(left);
    trace!("sessions::overlaps: result={result}");
    result
}

/// Measure how well a session fits a title.
///
/// Parameters: session - candidate; title - comparable title; task - its task.
/// Returns: the length of the longest text they share, or zero.
fn score(session: &Candidate, title: &str, task: &str) -> usize {
    trace!("sessions::score: session={session:?} title={title:?} task={task:?}");
    let last = |path: &str| path.trim_end_matches('/').rsplit('/').next().unwrap_or_default().to_owned();
    let mut keys: Vec<String> = [&session.task, &session.project, &last(&session.path)]
        .into_iter()
        .filter(|key| key.chars().count() >= 3)
        .map(|key| default_case_fold_str(key))
        .collect();
    if session.task.contains('/') {
        // The task can be a long command, so compare its last folder too.
        keys.push(default_case_fold_str(&last(&session.task)));
    }
    let fits = |key: &&String| overlaps(key, title) || !task.is_empty() && overlaps(key, task);
    let result = keys.iter().filter(fits).map(|key| key.chars().count()).max().unwrap_or(0);
    trace!("sessions::score: result={result}");
    result
}

/// Find the one session that a window title belongs to.
///
/// Parameters: request - sessions and title.
/// Returns: the session's index, or nothing when none or several fit.
pub fn match_title(request: &Titled) -> Option<usize> {
    trace!("sessions::match_title: request={request:?}");
    let title = plain(&request.title);
    if title.is_empty() {
        trace!("sessions::match_title: result=None");
        return None;
    }
    let task = summary(&title);
    let sessions = &request.sessions;
    let mut fitting: Vec<usize> = (0..sessions.len())
        .filter(|index| {
            let own = plain(&sessions[*index].task);
            !own.is_empty() && (own == title || own == task)
        })
        .collect();
    if fitting.is_empty() {
        let scores: Vec<_> = sessions.iter().map(|session| score(session, &title, &task)).collect();
        let best = scores.iter().copied().max().filter(|best| *best > 0);
        fitting = (0..sessions.len()).filter(|index| Some(scores[*index]) == best).collect();
    }
    let owners: HashSet<_> =
        fitting.iter().map(|index| (&sessions[*index].owner, &sessions[*index].path)).collect();
    let result = fitting.first().copied().filter(|_| owners.len() == 1);
    trace!("sessions::match_title: result={result:?}");
    result
}

/// Find the notes whose saved title fits a window title.
///
/// Parameters: request - notes and title.
/// Returns: note identifiers from the closest kind of match only.
pub fn match_notes(request: &Notes) -> Vec<String> {
    trace!("sessions::match_notes: request={request:?}");
    let title = plain(&request.title);
    let task = summary(&title);
    let mut kinds = [Vec::new(), Vec::new(), Vec::new()];
    for (id, saved) in &request.notes {
        let saved = saved.as_deref().unwrap_or_default().split_whitespace().collect::<Vec<_>>().join(" ");
        if title.is_empty() || saved.chars().count() < 3 {
            continue;
        }
        let own = default_case_fold_str(&saved);
        let own_task = summary(&own);
        let kind = if own == title || !own_task.is_empty() && own_task == task {
            0
        } else if overlaps(&own, &title) {
            1
        } else if !own_task.is_empty()
            && (overlaps(&own_task, &title) || !task.is_empty() && overlaps(&own_task, &task))
        {
            2
        } else {
            continue;
        };
        kinds[kind].push(id.clone());
    }
    let result = kinds.into_iter().find(|ids| !ids.is_empty()).unwrap_or_default();
    trace!("sessions::match_notes: result={result:?}");
    result
}
