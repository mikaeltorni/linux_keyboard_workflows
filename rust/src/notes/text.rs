//! Text rules shared with the Python store.

use crate::trace;

/// Report whether Python treats a character as whitespace.
///
/// Parameters: character - the character to test.
/// Returns: whether `str.strip` would remove it.
pub fn is_space(character: char) -> bool {
    character.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&character)
}

/// Remove surrounding whitespace the way `str.strip` does.
///
/// Parameters: text - the text to trim.
/// Returns: the trimmed slice.
pub fn strip(text: &str) -> &str {
    trace!("strip: characters={}", text.len());
    let result = text.trim_matches(is_space);
    trace!("strip: characters={}", result.len());
    result
}

/// Split legacy note text into its non-blank, trimmed lines.
///
/// Parameters: text - contents of a legacy notes file.
/// Returns: one string per note.
pub fn note_lines(text: &str) -> Vec<String> {
    trace!("note_lines: characters={}", text.len());
    let breaks = |character| {
        matches!(character, '\n'..='\r' | '\u{1c}'..='\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}')
    };
    let result: Vec<String> =
        text.split(breaks).map(strip).filter(|line| !line.is_empty()).map(String::from).collect();
    trace!("note_lines: count={}", result.len());
    result
}
