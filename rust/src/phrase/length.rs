//! Lengths of time and clock times.

use super::words;
use crate::trace;

/// Longest accepted length in minutes, about 2.7 million years.
const LONGEST: i64 = 999_999_999 * 1440;

/// Read digits.
///
/// Parameters: text - possible number.
/// Returns: its value, or nothing for other text and huge numbers.
pub fn number(text: &str) -> Option<i64> {
    trace!("length::number: text={text}");
    let digits = !text.is_empty() && text.bytes().all(|byte| byte.is_ascii_digit());
    let result = digits.then(|| text.parse().ok()).flatten();
    trace!("length::number: result={result:?}");
    result
}

/// Read a clock time such as `9`, `9.30` or `9:30`.
///
/// Parameters: text - the time; half - `am`, `pm` or empty.
/// Returns: minutes since midnight, or nothing when it is no time.
pub fn clock(text: &str, half: &str) -> Option<i64> {
    trace!("length::clock: text={text} half={half}");
    let (hour, minute) = text.split_once(['.', ':']).unwrap_or((text, "0"));
    let (hour, minute) = (number(hour)?, number(minute)?);
    let hour = match half {
        "pm" if hour < 12 => hour + 12,
        "am" if hour == 12 => 0,
        _ => hour,
    };
    let result = (hour < 24 && minute < 60).then_some(hour * 60 + minute);
    trace!("length::clock: result={result:?}");
    result
}

/// Read the length at the start of some words, such as `1 h 30` or `1:30`.
///
/// Parameters: tokens - the words.
/// Returns: minutes and the number of words read, or nothing.
pub fn leading(tokens: &[String]) -> Option<(i64, usize)> {
    trace!("length::leading: tokens={tokens:?}");
    if let Some(minutes) = tokens.first().filter(|first| first.contains(':')).and_then(|first| clock(first, "")) {
        trace!("length::leading: minutes={minutes}");
        return Some((minutes, 1));
    }
    let (mut total, mut index, mut last_unit) = (0i64, 0, 0);
    while let Some(amount) = tokens.get(index).and_then(|token| number(token)) {
        if let Some(unit) = tokens.get(index + 1).and_then(|token| words::unit(token)) {
            total = total.checked_add(amount.checked_mul(unit)?)?;
            last_unit = unit;
            index += 2;
        } else if last_unit >= 60 && amount < 60 {
            // The minutes of "1 h 30".
            total = total.checked_add(amount)?;
            last_unit = 1;
            index += 1;
        } else {
            break;
        }
    }
    let result = (total > 0 && total <= LONGEST).then_some((total, index));
    trace!("length::leading: result={result:?}");
    result
}

/// Read a phrase that names only a length.
///
/// Parameters: phrase - what the user typed; a bare number means minutes.
/// Returns: minutes, or nothing when it names no length.
pub fn parse(phrase: &str) -> Option<i64> {
    trace!("length::parse: phrase={phrase}");
    let mut tokens = Vec::new();
    for token in words::split(phrase) {
        if words::FILLER.contains(&token.as_str()) {
            continue;
        }
        // Split "1.2.3" into "1.2" and "3"; dates have no meaning here.
        let mut parts = token.split_inclusive(['.', ':', '/', '-']).peekable();
        while let Some(part) = parts.next() {
            let text = part.trim_end_matches(['.', ':', '/', '-', '–', '—']);
            let joined = part.ends_with(['.', ':']).then(|| parts.next_if(|next| next.starts_with(|c: char| c.is_ascii_digit())));
            match joined.flatten() {
                Some(next) => tokens.push(format!("{part}{}", next.trim_end_matches(['.', ':', '/', '-']))),
                None if !text.is_empty() => tokens.push(text.to_owned()),
                None => {}
            }
        }
    }
    let (mut total, mut index) = (0i64, 0);
    while index < tokens.len() {
        let (minutes, used) = leading(&tokens[index..]).unwrap_or((0, 1));
        total = total.checked_add(minutes).filter(|total| *total <= LONGEST)?;
        index += used;
    }
    let bare = || match &tokens[..] {
        [only] => number(only).filter(|minutes| *minutes <= LONGEST),
        _ => None,
    };
    let result = Some(total).filter(|total| *total > 0).or_else(bare);
    trace!("length::parse: result={result:?}");
    result
}
