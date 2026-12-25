//! English and Finnish words of the date grammar. Finnish letters are written without dots.

use crate::trace;

/// Words without meaning of their own.
pub const FILLER: [&str; 11] = ["a", "an", "at", "on", "the", "klo", "kello", "please", "set", "to", "of"];

/// Weekday names from Monday to Sunday.
const WEEKDAYS: [&[&str]; 7] = [
    &["monday", "mon", "ma", "maanantai", "maanantaina"],
    &["tuesday", "tue", "tues", "ti", "tiistai", "tiistaina"],
    &["wednesday", "wed", "ke", "keskiviikko", "keskiviikkona"],
    &["thursday", "thu", "thur", "thurs", "to", "torstai", "torstaina"],
    &["friday", "fri", "pe", "perjantai", "perjantaina"],
    &["saturday", "sat", "la", "lauantai", "lauantaina"],
    &["sunday", "sun", "su", "sunnuntai", "sunnuntaina"],
];

/// Month names from January to December.
const MONTHS: [&[&str]; 12] = [
    &["january", "jan", "tammikuu", "tammikuuta"],
    &["february", "feb", "helmikuu", "helmikuuta"],
    &["march", "mar", "maaliskuu", "maaliskuuta"],
    &["april", "apr", "huhtikuu", "huhtikuuta"],
    &["may", "toukokuu", "toukokuuta"],
    &["june", "jun", "kesakuu", "kesakuuta"],
    &["july", "jul", "heinakuu", "heinakuuta"],
    &["august", "aug", "elokuu", "elokuuta"],
    &["september", "sep", "sept", "syyskuu", "syyskuuta"],
    &["october", "oct", "lokakuu", "lokakuuta"],
    &["november", "nov", "marraskuu", "marraskuuta"],
    &["december", "dec", "joulukuu", "joulukuuta"],
];

/// Find a name in a list of alternatives.
///
/// Parameters: names - alternatives per position; word - the word.
/// Returns: the position, if any.
fn position(names: &[&[&str]], word: &str) -> Option<i64> {
    trace!("words::position: names={} word={word}", names.len());
    let result = (0..).zip(names).find(|(_, names)| names.contains(&word)).map(|(index, _)| index);
    trace!("words::position: result={result:?}");
    result
}

/// Read a weekday name.
///
/// Parameters: word - the word.
/// Returns: 0 for Monday to 6 for Sunday, or nothing.
pub fn weekday(word: &str) -> Option<i64> {
    trace!("words::weekday: word={word}");
    let result = position(&WEEKDAYS, word);
    trace!("words::weekday: result={result:?}");
    result
}

/// Read a month name.
///
/// Parameters: word - the word.
/// Returns: 1 to 12, or nothing.
pub fn month(word: &str) -> Option<i64> {
    trace!("words::month: word={word}");
    let result = position(&MONTHS, word).map(|index| index + 1);
    trace!("words::month: result={result:?}");
    result
}

/// Read a unit of time.
///
/// Parameters: word - the word.
/// Returns: its length in minutes, or nothing.
pub fn unit(word: &str) -> Option<i64> {
    trace!("words::unit: word={word}");
    let result = match word {
        "min" | "mins" | "minute" | "minutes" | "m" | "minuutti" | "minuuttia" => Some(1),
        "h" | "hr" | "hrs" | "hour" | "hours" | "tunti" | "tuntia" => Some(60),
        "d" | "day" | "days" | "paiva" | "paivaa" => Some(1440),
        "w" | "week" | "weeks" | "viikko" | "viikkoa" => Some(10_080),
        _ => None,
    };
    trace!("words::unit: result={result:?}");
    result
}

/// Split a phrase into words, dates, times and dashes; other characters separate them.
///
/// Parameters: phrase - what the user typed.
/// Returns: the lowercase parts without Finnish dots.
pub fn split(phrase: &str) -> Vec<String> {
    trace!("words::split: phrase={phrase}");
    let text: Vec<char> = phrase
        .to_lowercase()
        .chars()
        .map(|letter| match letter {
            'ä' | 'å' => 'a',
            'ö' => 'o',
            other => other,
        })
        .collect();
    let digits = |from: usize| text[from.min(text.len())..].iter().take_while(|c| c.is_ascii_digit()).count();
    let mut result = Vec::new();
    let mut start = 0;
    while start < text.len() {
        let mut end = start + 1;
        if text[start].is_ascii_digit() {
            end = start + digits(start);
            let month = digits(end + 1).min(2);
            let day_at = end + 1 + month + 1;
            let day = digits(day_at).min(2);
            if end - start == 4 && text.get(end) == Some(&'-') && month > 0 && text.get(day_at - 1) == Some(&'-') && day > 0 {
                end = day_at + day;
            } else {
                while text.get(end).is_some_and(|c| matches!(c, '.' | ':' | '/')) && digits(end + 1) > 0 {
                    end += 1 + digits(end + 1);
                }
                end += usize::from(text.get(end) == Some(&'.'));
            }
        } else if text[start].is_ascii_lowercase() {
            end = start + text[start..].iter().take_while(|c| c.is_ascii_lowercase()).count();
        } else if !matches!(text[start], '-' | '–' | '—' | '/') {
            start = end;
            continue;
        }
        result.push(text[start..end].iter().collect());
        start = end;
    }
    trace!("words::split: result={result:?}");
    result
}
