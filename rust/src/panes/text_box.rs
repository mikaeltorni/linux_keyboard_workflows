//! The live input box at the bottom of an agent terminal.

use super::text::{strip, strip_end};
use crate::{pattern, trace};
use regex::Captures;

/// Read a prompt glyph, which Grok may put after a box bar.
///
/// Parameters: line - trimmed line.
/// Returns: the match, whose first group is the glyph.
pub fn prompt(line: &str) -> Option<Captures<'_>> {
    pattern!(r"^(?:[│┃]\s*)?([›❯>])\s*").captures(line)
}

/// Recognize a legend of keyboard shortcuts.
///
/// Its cells change when the selection moves, which is not agent output.
///
/// Parameters: line - pane line.
/// Returns: whether it holds only `Key:action` cells; one cell is not enough.
pub fn is_legend(line: &str) -> bool {
    let line = strip(line);
    let cells = pattern!(
        r"^[\w+\-↑↓←→/ ]{1,20}:[\w \-+/]{1,24}(?:\s*[│|]\s*[\w+\-↑↓←→/ ]{1,20}:[\w \-+/]{1,24})+$"
    );
    (line.contains(':') && line.contains(['│', '|']) && cells.is_match(line))
        || (line.contains("Ctrl+") && line.contains('│'))
}

/// Recognize footer decoration that may stand below the box.
///
/// Parameters: line - trimmed line.
/// Returns: whether it is empty or decoration.
fn is_chrome(line: &str) -> bool {
    let footer = pattern!(concat!(
        r"(?i)(?:Context\s+\d+%\s+left|",
        r"^\s*(?:⚠\s*)?(?:Weekly|5h) limit(?: left)?:|",
        r"^\s*\? for shortcuts(?:\s+⚠\s*\d+ warnings? · f2 to view)?\s*$|",
        r"^\s*⚠\s*\d+ warnings? · f2 to view\s*$|",
        r"^\s*gpt-[\w.-]+\s+(?:low|medium|high|xhigh|max|ultra)\b.*$|",
        r"Goal achieved\s*\(|bypass permissions|Shift\+Tab:mode|Ctrl\+x:shortcuts|for agents|",
        r"^\s*─{8,}\s*$|^\s*━{8,}\s*$|",
        r"^\s*[╭╮╯╰┌┐┘└][─━═\-╭╮╯╰┌┐┘└\s]*$|",
        // A border with a label, such as `╰──── Grok 4.5 (high) ─╯`. Drafts
        // start with a vertical bar, never a corner.
        r"^\s*[╭╮╯╰┌┐┘└][─━═]{2,}.*[─━═]+\s*[╭╮╯╰┌┐┘└]?\s*$|",
        r"^→:expand\b)",
    ));
    let count = |letter: char| line.chars().filter(|other| *other == letter).count();
    line.is_empty()
        || footer.is_match(line)
        || pattern!(r"^[─━═\-]{8,}$").is_match(line)
        || (count('·') >= 2
            && pattern!(r"(?i)(?:Context|tokens|used|always-approve|\bhigh\b|\bmedium\b|\blow\b)").is_match(line))
        || (count('|') >= 2
            && pattern!(r"(?i)(?:/\$?\d|/1\.0M|context|\$\d|\bmedium\b|\bhigh\b|\blow\b|\+\d)").is_match(line))
        || is_legend(line)
}

/// Recognize a notice that may stand between a banner and the prompt.
///
/// Parameters: line - trimmed line.
/// Returns: whether it is a usage notice.
fn is_notice(line: &str) -> bool {
    pattern!(concat!(
        r"(?i)^\s*(?:•\s+You have \d+ usage limit resets? available\.|",
        r"(?:⚠\s*)?Heads up, you have less than \d+% of your (?:weekly|5h) limit left\.)",
    ))
    .is_match(line)
}

/// Recognize a chat bullet.
///
/// Parameters: line - trimmed line.
/// Returns: whether it starts with one.
pub fn is_bullet(line: &str) -> bool {
    pattern!(r"^[•◆◇◈▪\-\*]\s").is_match(line)
}

/// Recognize agent output, as opposed to a wrapped draft.
///
/// Parameters: line - pane line.
/// Returns: whether an agent wrote it.
pub fn is_output(line: &str) -> bool {
    let line = strip(line);
    is_bullet(line) || is_notice(line) || pattern!(r"^[✻◎■]\s").is_match(line)
}

/// Find the live input box.
///
/// It is the lowest prompt with only decoration and wrapped draft below it.
/// With agent output below, the prompt was already submitted.
///
/// Parameters: lines - pane lines.
/// Returns: first and last line of the box, or nothing.
pub fn region(lines: &[&str]) -> Option<(usize, usize)> {
    trace!("text_box::region: lines={}", lines.len());
    let bottom = lines.iter().rposition(|line| !is_chrome(strip(line)));
    let result = bottom.and_then(|bottom| {
        for index in (0..=bottom).rev() {
            let line = strip(lines[index]);
            if line.is_empty() || (prompt(line).is_none() && is_output(line)) {
                return None;
            }
            if prompt(line).is_some() {
                let submitted = lines[index + 1..=bottom].iter().any(|line| is_output(line));
                return (!submitted).then_some((index, bottom));
            }
        }
        None
    });
    trace!("text_box::region: result={result:?}");
    result
}

/// Read the text typed into the box.
///
/// Parameters: lines - pane lines; region - where the box is.
/// Returns: the draft, empty for an untouched box.
pub fn draft(lines: &[&str], region: Option<(usize, usize)>) -> String {
    trace!("text_box::draft: region={region:?}");
    let mut parts = Vec::new();
    if let Some((start, end)) = region {
        for line in &lines[start..=end] {
            let line = strip(line);
            if is_chrome(line) {
                continue;
            }
            let body = prompt(line).map_or(line, |found| &line[found[0].len()..]);
            // Grok closes a padded draft line with a bar.
            let body = strip_end(body);
            let body = strip_end(body.strip_suffix('│').unwrap_or(body));
            if !body.is_empty() {
                parts.push(body);
            }
        }
    }
    let mut result = strip(&parts.join("\n")).to_owned();
    // Without colour a hint is known only by its words.
    if ["build anything", "how can i help you today?"].contains(&result.to_lowercase().as_str()) {
        result.clear();
    }
    trace!("text_box::draft: result={}", result.len());
    result
}

/// Empty the box, so that typing does not look like agent activity.
///
/// Parameters: lines - pane lines; region - where the box is.
/// Returns: the lines, with one bare prompt in place of the box.
pub fn without_draft<'a>(lines: &[&'a str], region: Option<(usize, usize)>) -> Vec<&'a str> {
    trace!("text_box::without_draft: region={region:?}");
    let mut result = lines.to_vec();
    if let Some((start, end)) = region {
        let glyph = lines[start..=end]
            .iter()
            .find_map(|line| prompt(strip(line)).and_then(|found| found.get(1)).map(|glyph| glyph.as_str()));
        result.splice(start..=end, [glyph.unwrap_or(">")]);
    }
    trace!("text_box::without_draft: result={}", result.len());
    result
}

/// Read the last line above the box that is neither decoration nor a notice.
///
/// Parameters: lines - pane lines; region - where the box is.
/// Returns: the trimmed line, or nothing.
pub fn line_above<'a>(lines: &[&'a str], region: Option<(usize, usize)>) -> Option<&'a str> {
    trace!("text_box::line_above: region={region:?}");
    let end = region.map_or(lines.len(), |(start, _)| start);
    let result = lines[..end].iter().rev().map(|line| strip(line)).find(|line| !is_chrome(line) && !is_notice(line));
    trace!("text_box::line_above: found={}", result.is_some());
    result
}
