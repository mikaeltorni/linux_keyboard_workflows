//! Key sequences for folders without a configured one.

use crate::trace;

/// Smallest number of letters taken from a folder name.
const SHORTEST: usize = 2;
/// Digits tried after every prefix of the name is taken.
const SUFFIXES: std::ops::RangeInclusive<u32> = 2..=9;

/// Split a folder name into lowercase words.
///
/// Parameters: name - folder name.
/// Returns: its runs of ASCII letters and digits.
pub fn words(name: &str) -> Vec<String> {
    trace!("sequence::words: name={name}");
    let result: Vec<String> = name
        .to_lowercase()
        .split(|character: char| !character.is_ascii_alphanumeric())
        .filter(|word| !word.is_empty())
        .map(str::to_owned)
        .collect();
    trace!("sequence::words: result={result:?}");
    result
}

/// Report whether typing one sequence would trigger or block another.
///
/// Parameters: candidate - new sequence; reserved - sequences in use.
/// Returns: true when either one starts with the other.
pub fn conflicts<S: AsRef<str>>(candidate: &str, reserved: &[S]) -> bool {
    trace!("sequence::conflicts: candidate={candidate} reserved={}", reserved.len());
    let result = reserved.iter().map(AsRef::as_ref).any(|taken| candidate.starts_with(taken) || taken.starts_with(candidate));
    trace!("sequence::conflicts: result={result}");
    result
}

/// Choose a short free sequence for a folder.
///
/// Parameters: name - folder name; reserved - sequences in use.
/// Returns: the initials, a longer prefix or a numbered form, or nothing when all are taken.
pub fn suggest<S: AsRef<str>>(name: &str, reserved: &[S]) -> Option<String> {
    trace!("sequence::suggest: name={name} reserved={}", reserved.len());
    let words = words(name);
    let slug = words.concat();
    let base = match &words[..] {
        [] => return None,
        [word] => word.chars().take(SHORTEST).collect(),
        _ => words.iter().filter_map(|word| word.chars().next()).collect::<String>(),
    };
    let result = std::iter::once(base.clone())
        .chain((base.len().max(SHORTEST)..=slug.len()).map(|length| slug[..length].to_owned()))
        .chain(SUFFIXES.map(|digit| format!("{base}{digit}")))
        .find(|candidate| !conflicts(candidate, reserved));
    trace!("sequence::suggest: result={result:?}");
    result
}
