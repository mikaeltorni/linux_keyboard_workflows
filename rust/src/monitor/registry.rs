//! Which saved session belongs to which note.

use super::paths::Paths;
use super::row::Row;
use crate::notes::title;
use crate::trace;
use serde::Deserialize;
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

/// Terminal session names that exist now.
pub type Live = HashSet<String>;

/// Records grouped by a key, in the order the keys first appeared.
struct Groups<'a>(Vec<(&'a str, Vec<&'a Row>)>);

/// An unfinished note that an agent may be working on.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Note {
    pub note_id: String,
    pub notes_file: String,
    pub project_path: String,
    pub text: String,
    pub agent_task: String,
}

/// Sessions launched for a note, and notes whose session stays unclear.
#[derive(Debug, Default)]
pub struct Direct<'a> {
    pub selected: BTreeMap<String, &'a Row>,
    pub ambiguous: BTreeMap<String, Vec<String>>,
}

/// Group records by key, leaving out those without one.
///
/// Parameters: rows - records; key - reads a record's key.
/// Returns: the groups in order of first appearance.
fn group<'a>(rows: &'a [Row], key: impl Fn(&'a Row) -> &'a str) -> Groups<'a> {
    trace!("registry::group: rows={}", rows.len());
    let mut places: HashMap<&str, usize> = HashMap::new();
    let mut groups: Vec<(&str, Vec<&Row>)> = Vec::new();
    for row in rows {
        let name = key(row);
        if name.is_empty() {
            continue;
        }
        let place = *places.entry(name).or_insert_with(|| {
            groups.push((name, Vec::new()));
            groups.len() - 1
        });
        groups[place].1.push(row);
    }
    trace!("registry::group: result={}", groups.len());
    Groups(groups)
}

/// Choose one session per note when several were launched for it.
///
/// The active agent's feature decides first. Otherwise a single live terminal
/// is safe. Anything else stays unclear.
///
/// Parameters: registry - saved sessions; agents - tracked agents; live - running terminals.
/// Returns: chosen sessions and unclear notes.
pub fn select_direct<'a>(registry: &'a [Row], agents: &[Row], live: &Live) -> Direct<'a> {
    trace!("registry::select_direct: registry={} agents={}", registry.len(), agents.len());
    let mut result = Direct::default();
    let agents: HashMap<&str, Vec<&Row>> = group(agents, Row::agent_note).0.into_iter().collect();
    for (note, rows) in group(registry, Row::session_note).0 {
        let rows: Vec<&Row> = rows.into_iter().filter(|row| !row.identity().is_empty()).collect();
        let exact = exact_sessions(&rows, agents.get(note).map_or(&[], Vec::as_slice), live);
        let running: Vec<&Row> = rows.iter().copied().filter(|row| live.contains(row.tmux_name.get())).collect();
        let chosen = match (rows.as_slice(), exact.len(), running.as_slice()) {
            ([], ..) => continue,
            ([only], ..) => Some(*only),
            (_, 1, _) => exact.into_values().next(),
            (_, 0, [only]) => Some(*only),
            _ => None,
        };
        if let Some(row) = chosen {
            result.selected.insert(note.to_owned(), row);
        } else {
            let mut names: Vec<String> = rows.iter().map(|row| row.identity().to_owned()).collect();
            names.sort();
            result.ambiguous.insert(note.to_owned(), names);
        }
    }
    trace!("registry::select_direct: selected={} ambiguous={}", result.selected.len(), result.ambiguous.len());
    result
}

/// Find sessions that share a feature with one of a note's agents.
///
/// Parameters: rows - the note's sessions; agents - the note's agents; live - running terminals.
/// Returns: matching sessions by identity.
fn exact_sessions<'a>(rows: &[&'a Row], agents: &[&Row], live: &Live) -> BTreeMap<String, &'a Row> {
    trace!("registry::exact_sessions: rows={} agents={}", rows.len(), agents.len());
    let mut result = BTreeMap::new();
    for agent in agents.iter().filter(|agent| !agent.agent_feature().is_empty()) {
        let kind = agent.kind.get();
        for row in rows {
            if row.session_feature() == agent.agent_feature()
                && (kind.is_empty() || row.kind.get() == kind)
                && (agent.is_active() || live.contains(row.tmux_name.get()))
            {
                result.insert(row.identity().to_owned(), *row);
            }
        }
    }
    trace!("registry::exact_sessions: result={}", result.len());
    result
}

/// Choose one tracked agent for each note that agents name.
///
/// Parameters: agents - tracked agents; selected - session chosen for each note.
/// Returns: agents by note, without unclear ones.
pub fn linked_agents<'a>(agents: &'a [Row], selected: &BTreeMap<String, &Row>) -> BTreeMap<String, &'a Row> {
    trace!("registry::linked_agents: agents={}", agents.len());
    let mut result = BTreeMap::new();
    for (note, rows) in group(agents, Row::agent_note).0 {
        let exact: Vec<&Row> = selected.get(note).map_or_else(Vec::new, |session| {
            let (feature, kind) = (session.session_feature(), session.kind.get());
            let same = |row: &&Row| {
                !feature.is_empty() && row.agent_feature() == feature && (kind.is_empty() || row.kind.get() == kind)
            };
            rows.iter().copied().filter(same).collect()
        });
        let active: Vec<&Row> = rows.iter().copied().filter(|row| row.is_active()).collect();
        let chosen = [exact, active, rows].into_iter().find(|found| found.len() == 1);
        if let Some(found) = chosen {
            result.insert(note.to_owned(), found[0]);
        }
    }
    trace!("registry::linked_agents: result={}", result.len());
    result
}

/// List the projects a saved session ran in.
///
/// Parameters: row - saved session; paths - path resolver.
/// Returns: comparable project paths.
fn session_projects(row: &Row, paths: &Paths) -> [String; 2] {
    [paths.normalize(row.project_path.get()), paths.normalize(row.session_directory())]
}

/// Match notes to sessions that were launched without a note id.
///
/// The launch command must contain the note's whole text, in the same project,
/// and the match must be the only one in both directions.
///
/// Parameters: registry - saved sessions; notes - unfinished notes; paths - path resolver.
/// Returns: sessions by note.
pub fn attachable<'a>(registry: &'a [Row], notes: &[Note], paths: &Paths) -> BTreeMap<String, &'a Row> {
    trace!("registry::attachable: registry={} notes={}", registry.len(), notes.len());
    let mut commands: Vec<(&Row, [String; 2], String)> = Vec::new();
    for row in registry.iter().filter(|row| row.session_note().is_empty() && !row.id.get().is_empty()) {
        if let Some(parts) = &row.launch_command {
            let parts: Vec<&str> = parts.iter().map(|part| part.0.as_str()).collect();
            commands.push((row, session_projects(row, paths), parts.join("\n")));
        }
    }
    let mut found: BTreeMap<String, Vec<&Row>> = BTreeMap::new();
    for note in notes {
        let (id, text, project) = (note.note_id.trim(), note.text.trim(), paths.normalize(&note.project_path));
        if id.is_empty() || text.is_empty() || project.is_empty() {
            continue;
        }
        let matches: Vec<&Row> = commands
            .iter()
            .filter(|(_, projects, command)| projects.contains(&project) && command.contains(text))
            .map(|(row, _, _)| *row)
            .collect();
        found.insert(id.to_owned(), matches);
    }
    found.retain(|_, rows| rows.len() == 1);
    let mut owners: HashMap<String, usize> = HashMap::new();
    for rows in found.values() {
        *owners.entry(rows[0].id.get().to_owned()).or_default() += 1;
    }
    let result: BTreeMap<String, &Row> =
        found.into_iter().map(|(note, rows)| (note, rows[0])).filter(|(_, row)| owners[row.id.get()] == 1).collect();
    trace!("registry::attachable: result={}", result.len());
    result
}

/// Recover sessions whose launch now belongs to a duplicate note.
///
/// The saved title only supports the match. Project, the whole prompt and the
/// title must agree, and a linked session is shared only with an untitled copy
/// of the same task or a note that is no longer in progress.
///
/// Parameters: registry - saved sessions; notes - unfinished notes; paths - path resolver.
/// Returns: sessions by note. Notes must not take titles or models from these.
pub fn titled<'a>(registry: &'a [Row], notes: &[Note], paths: &Paths) -> BTreeMap<String, &'a Row> {
    trace!("registry::titled: registry={} notes={}", registry.len(), notes.len());
    let mut found: BTreeMap<&str, Vec<&Row>> = BTreeMap::new();
    for note in notes {
        let (text, project) = (note.text.trim(), paths.normalize(&note.project_path));
        let Some(title) = title::split(&note.agent_task) else { continue };
        if text.is_empty() || project.is_empty() {
            continue;
        }
        for row in registry {
            if !row.id.get().is_empty()
                && row.summary.get() == title.summary
                && session_projects(row, paths).contains(&project)
                && has_prompt(row, text)
                && may_share(row, note, notes, paths)
            {
                found.entry(&note.note_id).or_default().push(row);
            }
        }
    }
    // A note with several matches still competes for each of them.
    let mut claims: HashMap<&str, BTreeSet<&str>> = HashMap::new();
    for (note, rows) in &found {
        for row in rows {
            claims.entry(row.id.get()).or_default().insert(note);
        }
    }
    let result: BTreeMap<String, &Row> = found
        .iter()
        .filter(|(_, rows)| rows.len() == 1 && claims[rows[0].id.get()].len() == 1)
        .map(|(note, rows)| ((*note).to_owned(), rows[0]))
        .collect();
    trace!("registry::titled: result={}", result.len());
    result
}

/// Tell whether a session was launched with exactly this task.
///
/// Parameters: row - saved session; text - trimmed note text.
/// Returns: whether one argument is the text, alone or followed by launcher instructions.
fn has_prompt(row: &Row, text: &str) -> bool {
    trace!("registry::has_prompt: text=<{} bytes>", text.len());
    let result = row.launch_command.iter().flatten().any(|part| {
        let prompt = part.get();
        let prompt = prompt.strip_prefix("/goal ").unwrap_or(prompt);
        prompt.strip_prefix(text).is_some_and(|rest| rest.is_empty() || rest.starts_with("\n\n"))
    });
    trace!("registry::has_prompt: result={result}");
    result
}

/// Tell whether a session may also open from a note it was not launched for.
///
/// Parameters: row - saved session; note - candidate; notes - unfinished notes; paths - path resolver.
/// Returns: whether the launch note is absent or an untitled copy of the candidate.
fn may_share(row: &Row, note: &Note, notes: &[Note], paths: &Paths) -> bool {
    trace!("registry::may_share: note={}", note.note_id);
    let owner_id = row.session_note();
    let owner = notes.iter().rev().find(|other| other.note_id == owner_id);
    let result = owner_id.is_empty()
        || (owner_id != note.note_id
            && paths.normalize(row.session_notes_file()) == paths.normalize(&note.notes_file)
            && owner.is_none_or(|owner| {
                owner.text.trim() == note.text.trim()
                    && paths.normalize(&owner.project_path) == paths.normalize(&note.project_path)
                    && owner.agent_task.trim().is_empty()
            }));
    trace!("registry::may_share: result={result}");
    result
}
