//! Lays out diff lines as padded rows that fit the review column.
use super::cells::CELLS;
use crate::trace;
use serde::{Deserialize, Serialize};

const ADDED: char = '\u{e00b}';
const REMOVED: char = '\u{e00c}';
const CONTEXT: char = '\u{e00d}';
const HUNK: char = '\u{e00e}';
/// Turns the character before it into a two-cell emoji.
const EMOJI: char = '\u{fe0f}';
const TAB: usize = 4;
/// How far back a row may end early to keep a word whole.
const WORD: usize = 40;

/// The lines of one file, as columns.
#[derive(Deserialize)]
pub struct Request {
    pub kinds: Vec<String>,
    pub texts: Vec<String>,
    pub old: Vec<Option<u32>>,
    pub new: Vec<Option<u32>>,
    /// Cells in one row.
    pub width: usize,
    /// Cells before the text of a continuation row.
    pub indent: usize,
}

/// The rows to draw, and the line each one came from.
#[derive(Debug, Serialize)]
pub struct Rows {
    pub rows: Vec<String>,
    pub owners: Vec<usize>,
}

/// Measure one character that is not an emoji selector.
///
/// Parameters: letter - character.
/// Returns: cells it takes.
fn cells(letter: char) -> usize {
    // Called for every character of a review, so it does not print.
    let code = letter as u32;
    if code < 0x80 {
        return 1;
    }
    let after = CELLS.partition_point(|range| range.0 <= code);
    match after.checked_sub(1).map(|index| CELLS[index]) {
        Some((_, last, count)) if code <= last => count.into(),
        _ => 1,
    }
}

/// Take the longest start of a text that fits.
///
/// Parameters: text - characters; limit - most cells.
/// Returns: characters taken and the cells they use.
fn fit(text: &[char], limit: usize) -> (usize, usize) {
    // Called for every row of a review, so it does not print.
    let (mut used, mut previous) = (0, 0);
    for (index, letter) in text.iter().enumerate() {
        let added = if *letter == EMOJI {
            let promoted = usize::from(previous == 1);
            previous += promoted;
            promoted
        } else {
            previous = cells(*letter);
            previous
        };
        if used + added > limit {
            return (index, used);
        }
        used += added;
    }
    (text.len(), used)
}

/// Measure text in cells.
///
/// Parameters: text - visible text.
/// Returns: the cells it uses.
pub fn width_of(text: &str) -> usize {
    // Called for every row of a review, so it does not print.
    if text.is_ascii() {
        return text.len();
    }
    fit(&text.chars().collect::<Vec<_>>(), usize::MAX).1
}

/// Decide whether Python would strip a character.
///
/// Parameters: letter - character.
/// Returns: whether it is a space.
fn is_space(letter: &char) -> bool {
    // Called for every row of a review, so it does not print.
    letter.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(letter)
}

/// Write one line with its numbers, and tabs as spaces.
///
/// Parameters: kind - line kind; text - source; old, new - line numbers, if any.
/// Returns: the color marker and the visible characters.
fn draw(kind: &str, text: &str, old: Option<u32>, new: Option<u32>) -> (char, Vec<char>) {
    // Called for every line of a review, so it does not print.
    let show = |number: Option<u32>| {
        number.filter(|number| *number != 0).map(|number| number.to_string()).unwrap_or_default()
    };
    let new_or_old = new.filter(|number| *number != 0).or(old);
    let (marker, start) = match kind {
        "deleted" => (REMOVED, "  ".to_owned()),
        "hunk" => (HUNK, " ".repeat(11)),
        "removed" => (REMOVED, format!("  {:>4}{:>4}│ -", show(old), "")),
        "context" => (CONTEXT, format!("  {:>4}{:>4} │  ", "", show(new_or_old))),
        "added" => (ADDED, format!("  {:>4}{:>4} │ +", show(old), show(new))),
        _ => (CONTEXT, format!("  {:>4}{:>4} │  ", show(old), show(new))),
    };
    let mut result = Vec::with_capacity(start.len() + text.len());
    let mut column = 0;
    for letter in start.chars().chain(text.chars()) {
        if letter == '\t' {
            let count = TAB - column % TAB;
            result.extend(std::iter::repeat_n(' ', count));
            column += count;
        } else {
            result.push(letter);
            column = if matches!(letter, '\n' | '\r') { 0 } else { column + 1 };
        }
    }
    (marker, result)
}

/// Lay out the lines of one file. Long lines continue on indented rows.
///
/// Parameters: request - lines and sizes.
/// Returns: rows padded to the full width, or why the request is unusable.
pub fn lay_out(request: &Request) -> Result<Rows, String> {
    let Request { kinds, texts, old, new, width, indent } = request;
    trace!("rows::lay_out: lines={} width={width} indent={indent}", kinds.len());
    if [texts.len(), old.len(), new.len()] != [kinds.len(); 3] {
        return Err("the line columns differ in length".into());
    }
    // A row holds at least one wide character and the continuation mark.
    if *width < indent + 3 {
        return Err("the row is too narrow".into());
    }
    let mut result = Rows { rows: Vec::with_capacity(kinds.len()), owners: Vec::with_capacity(kinds.len()) };
    for index in 0..kinds.len() {
        let (marker, body) = draw(&kinds[index], &texts[index], old[index], new[index]);
        let mut push = |indent: usize, text: &[char], mark: &str, used: usize| {
            let mut row = String::with_capacity(width + 8);
            row.push(marker);
            row.extend(std::iter::repeat_n(' ', indent));
            row.extend(text);
            row.push_str(mark);
            row.extend(std::iter::repeat_n(' ', width.saturating_sub(indent + used)));
            result.rows.push(row);
            result.owners.push(index);
        };
        let (mut rest, mut before) = (body.as_slice(), 0);
        loop {
            let budget = width - before;
            let (count, used) = fit(rest, budget);
            if count == rest.len() {
                // Only a wrapped line loses the spaces at its end.
                let kept = if before == 0 { count } else { trimmed(rest) };
                let used = if kept == count { used } else { fit(&rest[..kept], budget).1 };
                push(before, &rest[..kept], "", used);
                break;
            }
            let mut cut = fit(rest, budget - 1).0;
            let from = cut.saturating_sub(WORD);
            if let Some(space) = rest[from..cut].iter().rposition(|letter| *letter == ' ') {
                if from + space > 0 {
                    cut = from + space;
                }
            }
            let kept = trimmed(&rest[..cut]);
            let used = fit(&rest[..kept], budget).1;
            push(before, &rest[..kept], "…", used + 1);
            rest = &rest[cut..];
            let skipped = rest.iter().take_while(|letter| is_space(letter)).count();
            rest = &rest[skipped..];
            before = *indent;
            if rest.is_empty() {
                break;
            }
        }
    }
    trace!("rows::lay_out: result={}", result.rows.len());
    Ok(result)
}

/// Count the characters left without the spaces at the end.
///
/// Parameters: text - characters.
/// Returns: the count, or the full length when all are spaces.
fn trimmed(text: &[char]) -> usize {
    // Called for every row of a review, so it does not print.
    text.iter().rposition(|letter| !is_space(letter)).map_or(text.len(), |last| last + 1)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Lay out one line.
    ///
    /// Parameters: kind - line kind; text - source; width - cells in a row.
    /// Returns: its rows.
    fn rows(kind: &str, text: &str, width: usize) -> Vec<String> {
        trace!("rows: kind={kind} text={text} width={width}");
        let request = Request {
            kinds: vec![kind.into()],
            texts: vec![text.into()],
            old: vec![None],
            new: vec![Some(7)],
            width,
            indent: 12,
        };
        let result = lay_out(&request).unwrap().rows;
        trace!("rows: result={result:?}");
        result
    }

    /// Numbers, tabs, wide characters and emoji all pad to the same edge.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn pads_rows() {
        trace!("pads_rows: parameters=none");
        assert_eq!(rows("added", "a", 24), ["\u{e00b}         7 │ +a         "]);
        assert_eq!(rows("context", "\tb", 24), ["\u{e00d}         7 │    b       "]);
        assert_eq!(rows("deleted", "中⚑\u{fe0f}e\u{301}", 24), [format!("\u{e00c}  中⚑\u{fe0f}e\u{301}{}", " ".repeat(17))]);
        trace!("pads_rows: result=()");
    }

    /// Long lines end at a word and continue indented; long words are split.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn wraps_long_lines() {
        trace!("wraps_long_lines: parameters=none");
        let indent = " ".repeat(12);
        assert_eq!(
            rows("deleted", "one two three four five six", 24),
            [
                "\u{e00c}  one two three four…   ".to_owned(),
                format!("\u{e00c}{indent}five six    "),
            ]
        );
        let long = rows("deleted", &"x".repeat(70), 60);
        assert_eq!(long[0], format!("\u{e00c}  {}…", "x".repeat(57)));
        assert_eq!(long[1], format!("\u{e00c}{indent}{}{}", "x".repeat(13), " ".repeat(35)));
        trace!("wraps_long_lines: result=()");
    }

    /// Unequal columns and impossible widths are refused.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn refuses_bad_requests() {
        trace!("refuses_bad_requests: parameters=none");
        let mut request =
            Request { kinds: vec!["hunk".into()], texts: vec![], old: vec![None], new: vec![None], width: 24, indent: 12 };
        assert!(lay_out(&request).unwrap_err().contains("length"));
        request.texts.push("@@".into());
        request.width = 12;
        assert!(lay_out(&request).unwrap_err().contains("narrow"));
        trace!("refuses_bad_requests: result=()");
    }
}
