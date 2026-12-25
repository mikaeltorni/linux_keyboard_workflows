//! Python-compatible line and space handling for captured terminal text.

/// Split text where Python's `str.splitlines` does.
///
/// Parameters: text - captured text.
/// Returns: lines without their endings.
pub fn lines(text: &str) -> Vec<&str> {
    crate::trace!("text::lines: bytes={}", text.len());
    let mut result = Vec::new();
    let mut rest = text;
    while !rest.is_empty() {
        let Some((at, ending)) = rest.char_indices().find(|(_, letter)| is_ending(*letter)) else {
            result.push(rest);
            break;
        };
        let after = &rest[at + ending.len_utf8()..];
        result.push(&rest[..at]);
        rest = if ending == '\r' { after.strip_prefix('\n').unwrap_or(after) } else { after };
    }
    crate::trace!("text::lines: result={}", result.len());
    result
}

/// Recognize a line ending.
///
/// Parameters: letter - character to test.
/// Returns: whether a line ends there.
fn is_ending(letter: char) -> bool {
    matches!(letter, '\n'..='\r' | '\x1c'..='\x1e' | '\u{85}' | '\u{2028}' | '\u{2029}')
}

/// Recognize what Python counts as space.
///
/// Parameters: letter - character to test.
/// Returns: whether it is space.
pub fn is_space(letter: char) -> bool {
    letter.is_whitespace() || matches!(letter, '\x1c'..='\x1f')
}

/// Trim both ends.
///
/// Parameters: line - text to trim.
/// Returns: the text without outer space.
pub fn strip(line: &str) -> &str {
    line.trim_matches(is_space)
}

/// Trim the end.
///
/// Parameters: line - text to trim.
/// Returns: the text without trailing space.
pub fn strip_end(line: &str) -> &str {
    line.trim_end_matches(is_space)
}

/// Compile a fixed pattern once.
#[macro_export]
macro_rules! pattern {
    ($text:expr) => {{
        static PATTERN: std::sync::LazyLock<regex::Regex> =
            std::sync::LazyLock::new(|| regex::Regex::new($text).expect("fixed pattern"));
        &*PATTERN
    }};
}
