//! Which running agent works on a note that no record names.

use super::paths::Paths;
use super::registry::{Live, Note};
use super::row::Row;
use super::terminal;
use crate::trace;
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// How sure a match is; a higher value wins.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Strength {
    Project,
    Prompt,
}

/// Agents by note, and notes left alone because they claim the same agent.
#[derive(Debug, Default)]
pub struct Claims<'a> {
    pub matched: BTreeMap<String, &'a Row>,
    pub contested: BTreeMap<String, Vec<String>>,
}

/// Match notes to agents so that one agent serves one note.
///
/// Parameters: agents - tracked agents; notes - unfinished notes; live - running terminals;
///     terminals - terminal of each directly linked note; paths - path resolver.
/// Returns: clear matches and contested agents.
pub fn claims<'a>(
    agents: &'a [Row],
    notes: &[Note],
    live: &Live,
    terminals: &BTreeMap<String, String>,
    paths: &Paths,
) -> Claims<'a> {
    trace!("handoff::claims: agents={} notes={}", agents.len(), notes.len());
    let mut projects: HashMap<String, Vec<(usize, &Row)>> = HashMap::new();
    for (index, agent) in agents.iter().enumerate().filter(|(_, agent)| terminal::is_alive(agent, live, terminals)) {
        let folders = BTreeSet::from([paths.normalize(agent.cwd.get()), paths.normalize(agent.project_path.get())]);
        for folder in folders.into_iter().filter(|folder| !folder.is_empty()) {
            projects.entry(folder).or_default().push((index, agent));
        }
    }
    let mut claims: BTreeMap<String, Vec<(String, &Row, Strength)>> = BTreeMap::new();
    for note in notes {
        let (id, project) = (note.note_id.trim(), paths.normalize(&note.project_path));
        let Some(candidates) = projects.get(&project).filter(|_| !id.is_empty()) else { continue };
        if let Some((index, agent, strength)) = best(candidates, note) {
            claims.entry(identity(index, agent)).or_default().push((id.to_owned(), agent, strength));
        }
    }
    let mut result = Claims::default();
    for (agent_key, notes) in claims {
        let top = notes.iter().map(|claim| claim.2).max();
        let winners: Vec<_> = notes.iter().filter(|claim| Some(claim.2) == top).collect();
        if let [(note, agent, _)] = winners.as_slice() {
            result.matched.insert(note.clone(), agent);
        } else {
            // Guessing would show one run's activity on somebody else's task.
            result.contested.insert(agent_key, notes.into_iter().map(|claim| claim.0).collect());
        }
    }
    trace!("handoff::claims: matched={} contested={}", result.matched.len(), result.contested.len());
    result
}

/// Choose the agent in a project that works on a note.
///
/// Parameters: candidates - live agents in the note's project; note - the note.
/// Returns: the agent and how sure the match is, or nothing when unclear.
fn best<'a>(candidates: &[(usize, &'a Row)], note: &Note) -> Option<(usize, &'a Row, Strength)> {
    trace!("handoff::best: candidates={} note={}", candidates.len(), note.note_id);
    let text = note.text.trim();
    let exact: Vec<_> = candidates
        .iter()
        .filter(|(_, agent)| {
            !text.is_empty() && format!("{}\n{}", agent.command.0, agent.task_description.0).contains(text)
        })
        .collect();
    let result = match (exact.as_slice(), candidates) {
        ([(index, agent)], _) => Some((*index, *agent, Strength::Prompt)),
        // A saved title proves the note had its own conversation already.
        (_, [(index, agent)]) if note.agent_task.is_empty() => Some((*index, *agent, Strength::Project)),
        _ => None,
    };
    trace!("handoff::best: result={:?}", result.map(|found| found.2));
    result
}

/// Name one agent run.
///
/// Parameters: index - its place in the list, used when nothing names it; agent - the agent.
/// Returns: a key that no other agent has.
fn identity(index: usize, agent: &Row) -> String {
    let named = [("token", agent.token.get()), ("queue_id", agent.queue_id.get()), ("feature_key", agent.agent_feature())];
    let found = named.into_iter().find(|(_, value)| !value.is_empty());
    let result = found.map_or_else(|| format!("object:{index}"), |(field, value)| format!("{field}:{value}"));
    trace!("handoff::identity: index={index} result={result}");
    result
}
