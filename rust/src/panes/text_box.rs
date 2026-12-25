//! The live input box at the bottom of an agent terminal.

use super::text::{is_space, strip, strip_end};
use crate::{pattern, trace};
use regex::Captures;

/// Known idle placeholders shown inside an untouched composer.
const PLACEHOLDERS: &[&str] = &[
    "build anything",
    "how can i help you today?",
    "accept-edits mode: file edits auto-approved (shift+tab to cycle)",
    "auto mode: edits & safe commands auto-approved (shift+tab to cycle)",
    "plan mode: research & plan only (shift+tab to cycle)",
    "best-of-n mode: parallel arms, /model to pick models (shift+tab to cycle)",
];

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

/// Recognize a horizontal divider or top/bottom box border.
///
/// Parameters: line - trimmed line.
/// Returns: whether it separates panels rather than carrying draft text.
fn is_rule_or_border(line: &str) -> bool {
    trace!("text_box::is_rule_or_border: bytes={}", line.len());
    let result = pattern!(concat!(
        r"^(?:[─━═\-]{8,}|",
        r"[╭╮╯╰┌┐┘└][─━═\-╭╮╯╰┌┐┘└\s]*|",
        // A border with a label, such as `╰──── Grok 4.5 (high) ─╯`. Drafts
        // start with a vertical bar, never a corner.
        r"[╭╮╯╰┌┐┘└][─━═]{2,}.*[─━═]+\s*[╭╮╯╰┌┐┘└]?)$",
    ))
    .is_match(line);
    trace!("text_box::is_rule_or_border: result={result}");
    result
}

/// Recognize a status row inside Antigravity's subagent tray.
///
/// Parameters: line - trimmed line.
/// Returns: whether it is a subagent status row.
fn is_subagent_row(line: &str) -> bool {
    trace!("text_box::is_subagent_row: bytes={}", line.len());
    let result = pattern!(r"^[●○◉✓✗]\s+Agent\(").is_match(line);
    trace!("text_box::is_subagent_row: result={result}");
    result
}

/// Recognize idle placeholder text shown inside an empty input box.
///
/// Parameters: text - candidate draft text.
/// Returns: whether it matches a known placeholder after normalizing space.
fn is_placeholder(text: &str) -> bool {
    trace!("text_box::is_placeholder: bytes={}", text.len());
    let normalized = text
        .split(is_space)
        .filter(|part| !part.is_empty())
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let result = PLACEHOLDERS.contains(&normalized.as_str());
    trace!("text_box::is_placeholder: result={result}");
    result
}

/// Recognize footer decoration that may stand below the box.
///
/// Parameters: line - trimmed line.
/// Returns: whether it is empty or decoration.
fn is_chrome(line: &str) -> bool {
    trace!("text_box::is_chrome: bytes={}", line.len());
    let footer = pattern!(concat!(
        r"(?i)(?:Context\s+\d+%\s+left|",
        r"^\s*(?:⚠\s*)?(?:Weekly|5h) limit(?: left)?:|",
        r"^\s*\? for shortcuts(?:\s+⚠\s*\d+ warnings? · f2 to view)?(?:\s+(?:accept-edits|auto|plan|best-of-n|default)\s+·\s+.+)?\s*$|",
        r"^\s*⚠\s*\d+ warnings? · f2 to view\s*$|",
        r"^\s*gpt-[\w.-]+\s+(?:low|medium|high|xhigh|max|ultra)\b.*$|",
        r"Goal achieved\s*\(|bypass permissions|Shift\+Tab:mode|Ctrl\+x:shortcuts|for agents|",
        r"^→:expand\b)",
    ));
    let count = |letter: char| line.chars().filter(|other| *other == letter).count();
    let result = line.is_empty()
        || footer.is_match(line)
        || is_rule_or_border(line)
        || (count('·') >= 2
            && pattern!(
                r"(?i)(?:Context|tokens|used|always-approve|\b(?:minimal|low|medium|high|xhigh|max|ultra)\b|\bsubagent\(s\))"
            )
            .is_match(line))
        || (count('|') >= 2
            && pattern!(r"(?i)(?:/\$?\d|/1\.0M|context|\$\d|\bmedium\b|\bhigh\b|\blow\b|\+\d)").is_match(line))
        || is_legend(line);
    trace!("text_box::is_chrome: result={result}");
    result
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

/// Locate the last line of the live input box above footers and subagent trays.
///
/// Parameters: lines - pane lines.
/// Returns: index of the last candidate input-box line, or nothing.
fn find_bottom(lines: &[&str]) -> Option<usize> {
    trace!("text_box::find_bottom: lines={}", lines.len());
    let mut end = lines.len();
    let result = loop {
        let Some(bottom) = lines[..end].iter().rposition(|line| !is_chrome(strip(line))) else {
            break None;
        };
        if is_subagent_row(strip(lines[bottom])) {
            let mut tray_top = bottom;
            while tray_top > 0 {
                let prev = strip(lines[tray_top - 1]);
                if is_subagent_row(prev) || prev.is_empty() {
                    tray_top -= 1;
                } else {
                    break;
                }
            }
            if tray_top > 0 && is_rule_or_border(strip(lines[tray_top - 1])) {
                end = tray_top - 1;
                continue;
            }
        }
        break Some(bottom);
    };
    trace!("text_box::find_bottom: result={result:?}");
    result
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
    let bottom = find_bottom(lines);
    let result = bottom.and_then(|bottom| {
        for index in (0..=bottom).rev() {
            let line = strip(lines[index]);
            if line.is_empty()
                || is_rule_or_border(line)
                || (prompt(line).is_none() && is_output(line))
            {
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
    trace!("text_box::draft: lines={} region={region:?}", lines.len());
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
    if is_placeholder(&result) {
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

#[cfg(test)]
mod tests {
    use super::*;

    /// Antigravity mode placeholders and footers clear drafts while near-misses stay drafts.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn antigravity_placeholders_and_footers_are_ignored() {
        trace!("antigravity_placeholders_and_footers_are_ignored: parameters=none");
        let rule = "─".repeat(79);
        let cases = [
            (
                vec!["> Accept-edits mode: file edits auto-approved (shift+tab to cycle)"],
                "? for shortcuts                                accept-edits · Gemini Neon · high · 1 subagent(s)",
            ),
            (
                vec!["> Auto mode: edits & safe commands", "  auto-approved (shift+tab to cycle)"],
                "? for shortcuts                                auto · Gemini Neon · max",
            ),
            (
                vec!["> Plan mode: research & plan only (shift+tab to cycle)"],
                "? for shortcuts                                plan · Gemini Neon",
            ),
            (
                vec!["> Best-of-N mode: parallel arms,", "  /model to pick models (shift+tab to cycle)"],
                "? for shortcuts                                best-of-n · Gemini Neon · xhigh",
            ),
        ];
        for (composer, footer) in cases {
            let mut rows = vec!["prior output", rule.as_str()];
            rows.extend(composer);
            rows.push(rule.as_str());
            rows.push(footer);
            let found = region(&rows);
            assert!(found.is_some());
            assert_eq!(draft(&rows, found), "");
        }
        assert!(is_chrome("accept-edits · Gemini Neon · minimal"));
        assert!(is_chrome("accept-edits · Gemini Neon · ultra"));
        assert!(is_chrome("accept-edits · Gemini Neon · 1 subagent(s)"));
        let near_miss = [
            rule.as_str(),
            "> Plan mode: research & plan only (shift+tab to cycle) for auth",
            rule.as_str(),
            "? for shortcuts",
        ];
        let found = region(&near_miss);
        assert!(found.is_some());
        assert_eq!(
            draft(&near_miss, found),
            "Plan mode: research & plan only (shift+tab to cycle) for auth"
        );
        trace!("antigravity_placeholders_and_footers_are_ignored: result=()");
    }

    /// Subagent trays are skipped and arbitrary panels below a closing rule never merge upward.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn subagent_trays_skip_and_rules_block_upward_merge() {
        trace!("subagent_trays_skip_and_rules_block_upward_merge: parameters=none");
        let rule = "─".repeat(79);
        let tray_pane = [
            "prior output",
            rule.as_str(),
            "> actual draft line",
            rule.as_str(),
            "  ● Agent(self: Worker) · Gemini Neon  Editing files · 5m44s",
            "  ✓ Agent(research: Scout) · Gemini Neon  Test environments risk le",
            rule.as_str(),
            "? for shortcuts                                accept-edits · Gemini Neon · high · 2 subagent(s)",
        ];
        let found = region(&tray_pane);
        assert_eq!(found, Some((2, 2)));
        assert_eq!(draft(&tray_pane, found), "actual draft line");

        let unknown_panel = [
            "prior output",
            rule.as_str(),
            "> actual draft line",
            rule.as_str(),
            "  Some unrelated panel row below the closing rule",
            rule.as_str(),
            "? for shortcuts",
        ];
        assert_eq!(region(&unknown_panel), None);
        trace!("subagent_trays_skip_and_rules_block_upward_merge: result=()");
    }
}
