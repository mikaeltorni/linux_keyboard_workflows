//! Which session opens from each note, and which titles notes may show.

use super::handoff;
use super::paths::Paths;
use super::registry::{self, Live, Note};
use super::row::Row;
use super::status::terminals;
use super::terminal;
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet, HashMap};

/// What was observed around the saved records.
#[derive(Debug, Default, Deserialize)]
#[serde(default)]
pub struct Seen {
    pub notes: Vec<Note>,
    pub live: Live,
    /// Terminal titles, or nothing when they could not be read.
    pub titles: Option<HashMap<String, String>>,
    /// Titles the notes showed before.
    pub shown: BTreeMap<String, String>,
}

/// Sessions and titles by note, with the cases left unclear.
#[derive(Debug, Default, Serialize)]
pub struct Links {
    /// Saved session of each note.
    pub sessions: BTreeMap<String, String>,
    /// Running terminal of each note.
    pub terminals: BTreeMap<String, String>,
    /// Notes with several launches, and the one that was chosen.
    pub duplicates: BTreeMap<String, String>,
    /// Notes with several launches where none could be chosen.
    pub ambiguous: BTreeMap<String, Vec<String>>,
    /// Sessions matched by saved title, which may only be opened.
    pub recovered: BTreeMap<String, String>,
    /// Agents that several notes claim.
    pub contested: BTreeMap<String, Vec<String>>,
    pub titles: BTreeMap<String, String>,
    /// Terminals of several notes, whose title belongs to none of them.
    pub shared: BTreeMap<String, Vec<String>>,
}

impl Links {
    /// Record a note's session unless the note has one.
    ///
    /// Parameters: self - links; note - note id; session - session id; name - terminal; live - running terminals.
    /// Returns: nothing.
    fn add(&mut self, note: &str, session: &str, name: &str, live: &Live) {
        trace!("Links::add: note={note} session={session} name={name}");
        self.sessions.insert(note.to_owned(), session.to_owned());
        if live.contains(name) {
            self.terminals.insert(note.to_owned(), name.to_owned());
        }
        trace!("Links::add: result=()");
    }
}

/// Link notes to sessions, from the surest evidence to the weakest.
///
/// Parameters: agents - tracked agents; saved - saved sessions; seen - current observations.
/// Returns: the links.
pub fn find(agents: &[Row], saved: &[Row], seen: &Seen) -> Links {
    trace!("links::find: agents={} saved={} notes={}", agents.len(), saved.len(), seen.notes.len());
    let (paths, live) = (Paths::default(), &seen.live);
    let direct = registry::select_direct(saved, agents, live);
    let mut result = Links { ambiguous: direct.ambiguous, ..Links::default() };
    let mut launches: HashMap<&str, usize> = HashMap::new();
    for row in saved.iter().filter(|row| !row.session_note().is_empty()) {
        *launches.entry(row.session_note()).or_default() += 1;
    }
    for (note, row) in &direct.selected {
        let (session, name) = (row.id.get(), row.tmux_name.get());
        if !session.is_empty() {
            result.add(note, session, name, live);
            if launches[note.as_str()] > 1 {
                result.duplicates.insert(note.clone(), session.to_owned());
            }
        } else if live.contains(name) {
            result.terminals.insert(note.clone(), name.to_owned());
        }
    }
    // A restored session may name a duplicate note while the original keeps its title.
    for (note, row) in registry::titled(saved, &seen.notes, &paths) {
        if !launches.contains_key(note.as_str()) {
            result.add(&note, row.id.get(), row.tmux_name.get(), live);
            result.recovered.insert(note, row.id.get().to_owned());
        }
    }
    let known = terminals(&direct.selected);
    let claims = handoff::claims(agents, &seen.notes, live, &known, &paths);
    let named = agents.iter().map(|agent| (agent.agent_note(), agent)).filter(|(note, _)| !note.is_empty());
    let matched = claims.matched.iter().map(|(note, agent)| (note.as_str(), *agent));
    let open: Vec<&Row> = saved.iter().filter(|row| live.contains(row.tmux_name.get())).collect();
    for (note, agent) in named.chain(matched) {
        if result.sessions.contains_key(note) || launches.contains_key(note) {
            continue;
        }
        let name = terminal::of_agent(agent, &open, live, &known, &paths).unwrap_or_default();
        let session = open.iter().rev().find(|row| row.tmux_name.get() == name && !row.id.get().is_empty());
        if let Some(session) = session.map(|row| row.id.get()).or_else(|| by_feature(agent, saved)) {
            result.add(note, session, &name, live);
        }
    }
    result.contested = claims.contested;
    for (note, row) in registry::attachable(saved, &seen.notes, &paths) {
        if !result.sessions.contains_key(&note) && !launches.contains_key(note.as_str()) {
            result.add(&note, row.id.get(), row.tmux_name.get(), live);
        }
    }
    add_titles(&mut result, seen);
    trace!("links::find: sessions={} terminals={}", result.sessions.len(), result.terminals.len());
    result
}

/// Find the only saved session of an agent's feature.
///
/// Parameters: agent - tracked agent; saved - saved sessions.
/// Returns: its id, or nothing when there are none or several.
fn by_feature<'a>(agent: &Row, saved: &'a [Row]) -> Option<&'a str> {
    let (feature, kind) = (agent.agent_feature(), agent.kind.get());
    trace!("links::by_feature: feature={feature} kind={kind}");
    let same = |row: &&Row| {
        row.session_feature() == feature && (kind.is_empty() || row.kind.get() == kind) && !row.id.get().is_empty()
    };
    let mut found = saved.iter().filter(|_| !feature.is_empty()).filter(same);
    let result = found.next().filter(|_| found.next().is_none()).map(|row| row.id.get());
    trace!("links::by_feature: result={result:?}");
    result
}

/// Give notes the titles of their terminals.
///
/// One title describes one task, so a terminal of several notes gives none. A
/// session that was only recovered by title gives none either.
///
/// Parameters: links - links found so far, completed here; seen - current observations.
/// Returns: nothing.
fn add_titles(links: &mut Links, seen: &Seen) {
    trace!("links::add_titles: terminals={}", links.terminals.len());
    let recovered: BTreeSet<&String> = links.recovered.keys().filter_map(|note| links.terminals.get(note)).collect();
    let own: Vec<(&String, &String)> = links.terminals.iter().filter(|(_, name)| !recovered.contains(name)).collect();
    if let Some(titles) = &seen.titles {
        let mut notes: BTreeMap<String, Vec<String>> = BTreeMap::new();
        for (note, name) in &own {
            notes.entry((*name).clone()).or_default().push((*note).clone());
        }
        notes.retain(|_, notes| notes.len() > 1);
        for (note, name) in own {
            let title = titles.get(name).map(|title| title.split_whitespace().collect::<Vec<_>>().join(" "));
            if let Some(title) = title.filter(|title| !title.is_empty() && !notes.contains_key(name)) {
                links.titles.insert(note.clone(), title);
            }
        }
        links.shared = notes;
    } else {
        let kept = own.into_iter().filter_map(|(note, _)| Some((note.clone(), seen.shown.get(note)?.clone())));
        links.titles = kept.collect();
    }
    trace!("links::add_titles: titles={} shared={}", links.titles.len(), links.shared.len());
}
