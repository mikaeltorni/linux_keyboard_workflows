//! What the running terminals show.

use super::clock::Moment;
use crate::panes::capture;
use crate::trace;
use serde::Deserialize;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::process::{Command, Stdio};

/// Lines read from the bottom of each terminal.
const LINES: usize = 40;

/// Running terminals and when each one opened.
pub type Open = BTreeMap<String, Option<Moment>>;

/// Titles and text of the running terminals.
#[derive(Clone, Debug, Default)]
pub struct Screens {
    /// Titles by terminal, or nothing when they could not be read.
    pub titles: Option<HashMap<String, String>>,
    pub text: HashMap<String, String>,
}

/// Terminals described by a caller instead of the running tmux.
#[derive(Clone, Debug, Default, Deserialize)]
#[serde(default)]
pub struct Given {
    live: BTreeSet<String>,
    starts: HashMap<String, Moment>,
    titles: Option<HashMap<String, String>>,
    text: HashMap<String, String>,
}

impl Given {
    /// List the described terminals.
    ///
    /// Parameters: self - description.
    /// Returns: names with their opening times.
    pub fn open(&self) -> Open {
        trace!("Given::open: live={}", self.live.len());
        let result: Open = self.live.iter().map(|name| (name.clone(), self.starts.get(name).copied())).collect();
        trace!("Given::open: result={}", result.len());
        result
    }

    /// Return the described screens.
    ///
    /// Parameters: self - description.
    /// Returns: titles and text.
    pub fn screens(&self) -> Screens {
        trace!("Given::screens: text={}", self.text.len());
        let result = Screens { titles: self.titles.clone(), text: self.text.clone() };
        trace!("Given::screens: result={}", result.text.len());
        result
    }
}

/// Run a tmux listing.
///
/// Parameters: arguments - tmux arguments.
/// Returns: its output, or nothing when tmux is missing or fails.
fn list(arguments: &[&str]) -> Option<String> {
    trace!("probe::list: arguments={arguments:?}");
    let output = Command::new("tmux").args(arguments).stdin(Stdio::null()).stderr(Stdio::null()).output();
    let output = output.ok().filter(|output| output.status.success());
    let result = output.map(|output| String::from_utf8_lossy(&output.stdout).into_owned());
    trace!("probe::list: result={:?} bytes", result.as_ref().map(String::len));
    result
}

/// Split a listing into agent terminals and their second column.
///
/// Parameters: text - lines of name, tab and value.
/// Returns: trimmed pairs, only for Agent Command Center terminals.
fn columns(text: &str) -> impl Iterator<Item = (&str, &str)> {
    let pairs = text.lines().map(|line| line.split_once('\t').unwrap_or((line, "")));
    pairs.map(|(name, value)| (name.trim(), value.trim())).filter(|(name, _)| name.starts_with("acc-"))
}

/// List the running agent terminals.
///
/// Parameters: none.
/// Returns: names with their opening times, none when tmux is not running.
pub fn open() -> Open {
    trace!("probe::open: parameters=none");
    let text = list(&["list-sessions", "-F", "#{session_name}\t#{session_created}"]).unwrap_or_default();
    let opened = |value: &str| value.parse::<i64>().ok().filter(|seconds| *seconds > 0);
    let result: Open = columns(&text)
        .map(|(name, value)| (name.to_owned(), opened(value).map(|seconds| Moment(seconds * 1_000_000))))
        .collect();
    trace!("probe::open: result={}", result.len());
    result
}

/// Read the running terminals.
///
/// Parameters: open - their names.
/// Returns: titles and text.
pub fn screens(open: &Open) -> Screens {
    trace!("probe::screens: open={}", open.len());
    let titles = list(&["list-windows", "-a", "-F", "#{session_name}\t#{window_name}"]).map(|text| {
        let named = columns(&text).map(|(name, title)| (name, title.split_whitespace().collect::<Vec<_>>().join(" ")));
        named.filter(|(_, title)| !title.is_empty()).map(|(name, title)| (name.to_owned(), title)).collect()
    });
    let names: Vec<String> = open.keys().cloned().collect();
    let text = capture::capture(&names, LINES).into_iter().filter_map(|(name, text)| Some((name, text?))).collect();
    let result = Screens { titles, text };
    trace!("probe::screens: result={}", result.text.len());
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Only agent terminals count, and a bad time does not hide one.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_listings() {
        trace!("reads_listings: parameters=none");
        let found: Vec<_> = columns("acc-a\t12\nother\t3\nacc-b\n").collect();
        assert_eq!(found, [("acc-a", "12"), ("acc-b", "")]);
        trace!("reads_listings: result=()");
    }
}
