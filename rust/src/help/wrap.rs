//! Word wrapping that may also break after a hyphen inside a word.

use crate::trace;

/// Wrap text, splitting only words longer than a whole line.
///
/// Parameters: text - single-line text; width - maximum characters per line, at least 1.
/// Returns: the lines without surrounding spaces, or one empty line for blank text.
pub fn wrap(text: &str, width: usize) -> Vec<String> {
    trace!("wrap: text={text:?}, width={width}");
    let mut lines = Vec::new();
    let mut line: Vec<char> = Vec::new();
    for chunk in chunks(text) {
        let mut chunk = chunk.as_slice();
        if line.len() + chunk.len() > width {
            if chunk.len() <= width || line.len() >= width {
                finish(&mut lines, &mut line);
            }
            while chunk.len() + line.len() > width {
                let space = width - line.len();
                // Prefer a hyphen over cutting through letters.
                let cut = match chunk[..space].iter().rposition(|&letter| letter == '-') {
                    Some(hyphen) if chunk[..hyphen].iter().any(|&letter| letter != '-') => {
                        hyphen + 1
                    }
                    _ => space,
                };
                line.extend(&chunk[..cut]);
                chunk = &chunk[cut..];
                finish(&mut lines, &mut line);
            }
        }
        if !line.is_empty() || chunk != [' '] {
            line.extend(chunk);
        }
    }
    finish(&mut lines, &mut line);
    if lines.is_empty() {
        lines.push(String::new());
    }
    trace!("wrap: lines={lines:?}");
    lines
}

/// Move the current line to the output unless it is blank.
///
/// Parameters: lines - finished lines; line - current line, emptied.
/// Returns: nothing.
fn finish(lines: &mut Vec<String>, line: &mut Vec<char>) {
    trace!("finish: lines={}, line={}", lines.len(), line.len());
    let text: String = line.drain(..).collect();
    if !text.trim_end().is_empty() {
        lines.push(text.trim_end().to_owned());
    }
    trace!("finish: result=()");
}

/// Split text into words, single spaces and the parts of hyphenated words.
///
/// Parameters: text - text to split.
/// Returns: pieces that a line may end after.
fn chunks(text: &str) -> Vec<Vec<char>> {
    trace!("chunks: text={text:?}");
    let mut result = Vec::new();
    for (index, word) in text.split_whitespace().enumerate() {
        if index > 0 {
            result.push(vec![' ']);
        }
        let letters: Vec<char> = word.chars().collect();
        let mut start = 0;
        for index in 0..letters.len() {
            if is_break(&letters, index) {
                result.push(letters[start..=index].to_vec());
                start = index + 1;
            }
        }
        result.push(letters[start..].to_vec());
    }
    trace!("chunks: result={}", result.len());
    result
}

/// Test for a hyphen with two letters on both sides, as in `re-open`.
///
/// Parameters: word - characters of one word; index - position to test.
/// Returns: true when a line may end after this character.
fn is_break(word: &[char], index: usize) -> bool {
    trace!("is_break: index={index}");
    let letter = |position: Option<usize>| {
        position
            .and_then(|position| word.get(position))
            .is_some_and(|letter| letter.is_alphabetic() || *letter == '_')
    };
    let result = word[index] == '-'
        && letter(index.checked_sub(1))
        && letter(index.checked_sub(2))
        && letter(Some(index + 1))
        && letter(Some(index + 2));
    trace!("is_break: result={result}");
    result
}

#[cfg(test)]
mod tests {
    use super::wrap;

    /// Break at spaces and hyphens before cutting long words.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn wraps_words() {
        println!("parameters=none");
        for (text, width, expected) in [
            ("", 5, vec![""]),
            ("one two", 7, vec!["one two"]),
            ("one two three", 7, vec!["one two", "three"]),
            ("a re-open now", 6, vec!["a re-", "open", "now"]),
            ("x-1 y", 3, vec!["x-1", "y"]),
            ("abcdefgh", 3, vec!["abc", "def", "gh"]),
            ("a bcdefgh", 4, vec!["a bc", "defg", "h"]),
        ] {
            assert_eq!(wrap(text, width), expected, "{text}");
        }
        println!("None");
    }
}
