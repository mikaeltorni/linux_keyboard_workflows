//! Reading many terminals with one tmux process.

use super::styling;
use crate::trace;
use std::collections::BTreeMap;
use std::process::{Command, Stdio};

/// Capture the bottom of each session's pane.
///
/// tmux stops at the first session it cannot find, so the rest is asked again.
///
/// Parameters: sessions - session names; line_count - lines of history to add.
/// Returns: plain text by session, nothing for one that cannot be read.
pub fn capture(sessions: &[String], line_count: usize) -> BTreeMap<String, Option<String>> {
    trace!("capture::capture: sessions={} line_count={line_count}", sessions.len());
    let mut result = BTreeMap::new();
    let mut rest: Vec<&String> = sessions.iter().filter(|name| !name.is_empty()).collect();
    while !rest.is_empty() {
        let texts = run(&rest, line_count);
        let read = texts.len();
        for (name, text) in rest.drain(..read).zip(&texts) {
            result.insert(name.clone(), Some(styling::plain(text)));
        }
        if !rest.is_empty() {
            result.insert(rest.remove(0).clone(), None);
        }
    }
    trace!("capture::capture: result={}", result.len());
    result
}

/// Run one tmux command for several sessions.
///
/// Parameters: sessions - session names; line_count - lines of history to add.
/// Returns: styled text of the sessions before the first unreadable one.
fn run(sessions: &[&String], line_count: usize) -> Vec<String> {
    trace!("capture::run: sessions={}", sessions.len());
    // Terminal text cannot foresee this line, so it cannot fake an ending.
    let ending = format!("kbw-end-{:016x}{:016x}", random(), random());
    let start = format!("-{}", line_count.max(1));
    let mut command = Command::new("tmux");
    for (index, session) in sessions.iter().enumerate() {
        if index > 0 {
            command.arg(";");
        }
        command.args(["capture-pane", "-p", "-e", "-t", session.as_str(), "-S", &start]);
        command.args([";", "display-message", "-p", &ending]);
    }
    let output = command.stdin(Stdio::null()).stderr(Stdio::null()).output();
    let text = output.map(|output| String::from_utf8_lossy(&output.stdout).into_owned()).unwrap_or_default();
    let mut result: Vec<String> = text.split(&format!("{ending}\n")).map(str::to_owned).collect();
    // What follows the last ending is empty, or belongs to an unreadable session.
    result.pop();
    trace!("capture::run: result={}", result.len());
    result
}

/// Draw a random number.
///
/// Parameters: none.
/// Returns: a value seeded by the operating system.
fn random() -> u64 {
    use std::hash::{BuildHasher, Hasher};
    std::collections::hash_map::RandomState::new().build_hasher().finish()
}
