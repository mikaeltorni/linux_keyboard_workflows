//! What one captured terminal says about its agent.

use super::text::{lines, strip, strip_end};
use super::{styling, text_box};
use crate::{pattern, trace};
use serde::Serialize;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::sync::{Arc, Mutex};

/// Captures to remember before starting over; each is at most a few kilobytes.
const MAX_REMEMBERED: usize = 256;

/// Everything the monitor reads from one capture.
#[derive(Debug, Serialize)]
pub struct Facts {
    /// Whether a live input box is visible.
    pub text_box: bool,
    /// Text typed into that box.
    pub draft: String,
    /// The capture with an emptied box.
    pub without_draft: String,
    /// Lines an agent may have written.
    pub meaningful: Vec<String>,
    /// Hash that changes only when the agent writes.
    pub fingerprint: String,
    /// Whether a session goal is active.
    pub goal: bool,
    /// Whether the agent has written anything yet.
    pub output: bool,
    /// Message that blocks the run.
    pub stopped: Option<String>,
    /// Interruption banner, only directly above the box.
    pub interrupted: Option<String>,
}

/// Read one capture.
///
/// Parameters: capture - pane text.
/// Returns: its facts.
pub fn read(capture: &str) -> Facts {
    trace!("facts::read: bytes={}", capture.len());
    let rows: Vec<&str> = lines(capture).into_iter().map(strip_end).collect();
    let region = text_box::region(&rows);
    let emptied = text_box::without_draft(&rows, region);
    let meaningful: Vec<String> = emptied.iter().filter_map(|line| meaningful(line)).collect();
    let plain = styling::plain(capture);
    let limit = pattern!(r"(?i)selected model is at capacity|stop and wait for limit to reset");
    let result = Facts {
        text_box: region.is_some(),
        draft: text_box::draft(&rows, region),
        without_draft: if region.is_some() { emptied.join("\n") } else { capture.to_owned() },
        fingerprint: hex(&Sha256::digest(meaningful.join("\n"))),
        meaningful,
        goal: has_goal(&plain),
        output: lines(&plain).into_iter().any(is_reply),
        stopped: rows.iter().map(|line| strip(line)).find(|line| is_status(line) && limit.is_match(line)).map(str::to_owned),
        interrupted: text_box::line_above(&rows, region)
            .filter(|line| is_status(line) && pattern!(r"(?i)conversation interrupted").is_match(line))
            .map(str::to_owned),
    };
    trace!("facts::read: fingerprint={}", result.fingerprint);
    result
}

/// Read a capture, or reuse the facts of the same text.
///
/// Most terminals do not change between two looks, and reading one takes many patterns.
///
/// Parameters: capture - pane text.
/// Returns: its facts.
pub fn remembered(capture: &str) -> Arc<Facts> {
    static KNOWN: Mutex<BTreeMap<String, Arc<Facts>>> = Mutex::new(BTreeMap::new());
    trace!("facts::remembered: bytes={}", capture.len());
    let kept = KNOWN.lock().unwrap_or_else(|error| error.into_inner()).get(capture).cloned();
    let result = kept.unwrap_or_else(|| {
        let fresh = Arc::new(read(capture));
        let mut known = KNOWN.lock().unwrap_or_else(|error| error.into_inner());
        if known.len() >= MAX_REMEMBERED {
            known.clear();
        }
        known.insert(capture.to_owned(), fresh.clone());
        fresh
    });
    trace!("facts::remembered: fingerprint={}", result.fingerprint);
    result
}

/// Write bytes as hexadecimal digits.
///
/// Parameters: bytes - data to write.
/// Returns: two lowercase digits for each byte.
fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|byte| format!("{byte:02x}")).collect()
}

/// Recognize agent output other than a welcome banner.
///
/// Parameters: line - plain pane line.
/// Returns: whether the agent has started writing.
fn is_reply(line: &str) -> bool {
    text_box::is_output(line) && !pattern!(r"(?i)^[✻✳✽◎*]?\s*Welcome to\b").is_match(strip(line))
}

/// Reduce a line to what an agent wrote.
///
/// Counters, legends, borders and scrollbars change without the agent writing.
///
/// Parameters: line - pane line.
/// Returns: its bare text, or nothing for decoration.
fn meaningful(line: &str) -> Option<String> {
    let status = pattern!(concat!(
        r"(?i)(?:bypass permissions|for agents|^\s*⏵|^[─━\-=]{8,}|\d+\.\d*k/\d+\.\d*k|\$\d+\.\d+\s*$|",
        r"^\s*✻\s+\w+\s+for\s+\d+[smhd]|^\s*◎\s*/goal\s+active\s+\(|",
        r"^\s*•\s+You have \d+ usage limit reset available\.|^\s*•\s+(?:Working|Waiting)\s+\()",
    ));
    if strip(line).is_empty() || status.is_match(line) || text_box::is_legend(line) {
        return None;
    }
    let decoration = "│┃╭╮╯╰┌┐┘└├┤┬┴┼╞╡╟╢╔╗╚╝║─━═┄┈┆┊▏▎▍▌▋▊▉█▐░▒▓";
    let mut result = String::with_capacity(line.len());
    for word in line.split(|letter| super::text::is_space(letter) || decoration.contains(letter)) {
        if !word.is_empty() {
            if !result.is_empty() {
                result.push(' ');
            }
            result.push_str(word);
        }
    }
    (!result.is_empty()).then_some(result)
}

/// Recognize a line that may be a status message, not quoted chat.
///
/// Parameters: line - trimmed line.
/// Returns: whether the agent program itself may have shown it.
fn is_status(line: &str) -> bool {
    let quoted = pattern!(concat!(
        r"(?i)Reason:|Evidence:|verifier|false positive|should have heard|",
        r#"Re-ran|Fixed the|Audible verification|stale like ["']"#,
    ));
    !line.is_empty()
        && line.chars().count() <= 160
        && !pattern!(r"^\d+\s+\S").is_match(line)
        && !text_box::is_bullet(line)
        && !quoted.is_match(line)
        && !line.contains("we should make it STOPPED")
        && line.matches('"').count() < 2
}

/// Look for Claude's session goal status.
///
/// It has its own line, or ends a custom status line. That one counts only
/// below the closing rule of the input box, because chat may quote it.
///
/// Parameters: plain - capture without styling.
/// Returns: whether a goal is active.
fn has_goal(plain: &str) -> bool {
    trace!("facts::has_goal: bytes={}", plain.len());
    let result = plain.contains("/goal")
        && (pattern!(r"(?m)^[^\S\n]*◎[^\S\n]*/goal[^\S\n]+active[^\S\n]*\(").is_match(plain)
            || pattern!(r"(?m)^[^\S\n]*─{10,}[^\S\n]*$").find_iter(plain).last().is_some_and(|rule| {
                pattern!(r"[^\S\n]◎[^\S\n]*/goal[^\S\n]+active[^\S\n]*\(").is_match(&plain[rule.end()..])
            }));
    trace!("facts::has_goal: result={result}");
    result
}
