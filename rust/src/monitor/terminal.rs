//! Which terminal an agent runs in.

use super::paths::Paths;
use super::registry::Live;
use super::row::Row;
use crate::trace;
use std::collections::BTreeMap;

/// Build the terminal name Agent Command Center gives an agent.
///
/// Parameters: agent - tracked agent.
/// Returns: the name, or nothing when the agent has no token or program.
fn guessed(agent: &Row) -> Option<String> {
    let (token, kind) = (agent.token.get(), agent.kind.get());
    let slug: String = token.chars().filter(|letter| letter.is_alphanumeric()).take(12).collect();
    let slug = if slug.is_empty() { "session" } else { &slug };
    let result = (!token.is_empty() && !kind.is_empty()).then(|| format!("acc-{kind}-{slug}"));
    trace!("terminal::guessed: result={result:?}");
    result
}

/// Tell whether an agent still has a turn or a terminal.
///
/// Parameters: agent - tracked agent; live - running terminals; terminals - terminal of each linked note.
/// Returns: whether it is alive.
pub fn is_alive(agent: &Row, live: &Live, terminals: &BTreeMap<String, String>) -> bool {
    let linked = terminals.get(agent.agent_note());
    let result = agent.is_active()
        || live.contains(agent.tmux_name.get())
        || linked.is_some_and(|name| live.contains(name))
        || guessed(agent).is_some_and(|name| live.contains(&name));
    trace!("terminal::is_alive: result={result}");
    result
}

/// Find the running terminal of a tracked agent.
///
/// Its note, its own record and its feature are trusted in that order. A shared
/// project counts only when a single live session has it.
///
/// Parameters: agent - tracked agent; sessions - saved sessions with a live terminal;
///     live - running terminals; terminals - terminal of each linked note; paths - path resolver.
/// Returns: the terminal name, or nothing.
pub fn of_agent(
    agent: &Row,
    sessions: &[&Row],
    live: &Live,
    terminals: &BTreeMap<String, String>,
    paths: &Paths,
) -> Option<String> {
    trace!("terminal::of_agent: sessions={}", sessions.len());
    let (feature, kind) = (agent.agent_feature(), agent.kind.get());
    let linked = terminals.get(agent.agent_note()).map(String::as_str);
    let by_feature = || {
        let same = |row: &&&Row| row.session_feature() == feature && (kind.is_empty() || row.kind.get() == kind);
        (!feature.is_empty()).then(|| sessions.iter().find(same)).flatten().map(|row| row.tmux_name.get())
    };
    let result = [linked, Some(agent.tmux_name.get())]
        .into_iter()
        .flatten()
        .find(|name| live.contains(*name))
        .or_else(by_feature)
        .map(str::to_owned)
        .or_else(|| guessed(agent).filter(|name| live.contains(name)))
        .or_else(|| by_project(agent, sessions, paths));
    trace!("terminal::of_agent: result={result:?}");
    result
}

/// Find the only live session of an agent's program in its project.
///
/// Parameters: agent - tracked agent; sessions - saved sessions with a live terminal; paths - path resolver.
/// Returns: its terminal name, or nothing when there are none or several.
fn by_project(agent: &Row, sessions: &[&Row], paths: &Paths) -> Option<String> {
    trace!("terminal::by_project: sessions={}", sessions.len());
    let (project, kind) = (paths.normalize(agent.project_path.or(&agent.cwd)), agent.kind.get());
    if project.is_empty() || kind.is_empty() {
        trace!("terminal::by_project: result=None");
        return None;
    }
    let same = |row: &&&Row| row.kind.get() == kind && paths.normalize(row.project_path.get()) == project;
    let mut found = sessions.iter().filter(same);
    let result = found.next().filter(|_| found.next().is_none()).map(|row| row.tmux_name.get().to_owned());
    trace!("terminal::by_project: result={result:?}");
    result
}
