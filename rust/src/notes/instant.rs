//! Timestamps in every ISO 8601 form Python's `datetime.fromisoformat` accepts.

use super::Outcome;
use crate::trace;
use serde_json::{json, Value};
use std::time::{SystemTime, UNIX_EPOCH};

const DAY: i64 = 86_400_000_000;

/// A moment with the offset it was written in, both in microseconds.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Instant {
    pub utc: i64,
    pub offset: i64,
}

/// Parse a timestamp that names its timezone.
///
/// Parameters: value - stored timestamp.
/// Returns: the moment, or why the text is not acceptable.
pub fn parse(value: &str) -> Outcome<Instant> {
    trace!("instant::parse: value={value:?}");
    let characters: Vec<char> = value.chars().collect();
    let (local, offset) =
        parse_parts(&characters).ok_or_else(|| format!("Invalid isoformat string: {value:?}"))?;
    let offset = offset.ok_or("note timestamps must include a timezone")?;
    let result = Instant { utc: local - offset, offset };
    trace!("instant::parse: result={result:?}");
    Ok(result)
}

/// Split a stored timestamp into constructor fields for the Python compatibility type.
/// Parameters: arguments - object containing the stored timestamp text.
/// Returns: local calendar fields and the UTC offset in microseconds.
pub fn describe(arguments: Value) -> Outcome<Value> {
    trace!("instant::describe: arguments=<timestamp>");
    let value = arguments["value"]
        .as_str()
        .ok_or("note timestamp must be a string")?;
    let moment = parse(value)?;
    let local = moment.utc + moment.offset;
    let (year, month, day) = civil(local.div_euclid(DAY));
    let time = local.rem_euclid(DAY);
    let seconds = time / 1_000_000;
    let result = json!({
        "year": year,
        "month": month,
        "day": day,
        "hour": seconds / 3600,
        "minute": seconds / 60 % 60,
        "second": seconds % 60,
        "microsecond": time % 1_000_000,
        "offset": moment.offset,
    });
    trace!("instant::describe: result={result}");
    Ok(result)
}

/// Read the clock.
///
/// Parameters: none.
/// Returns: microseconds since 1970 in UTC.
pub fn now() -> i64 {
    trace!("instant::now: parameters=none");
    let elapsed = SystemTime::now().duration_since(UNIX_EPOCH).unwrap_or_default();
    let result = elapsed.as_micros() as i64;
    trace!("instant::now: result={result}");
    result
}

/// Write a UTC moment as notes store their creation time.
///
/// Parameters: utc - microseconds since 1970.
/// Returns: text such as `2030-01-01T08:00:00.000001+00:00`.
pub fn format_utc(utc: i64) -> String {
    trace!("instant::format_utc: utc={utc}");
    let (year, month, day) = civil(utc.div_euclid(DAY));
    let time = utc.rem_euclid(DAY);
    let seconds = time / 1_000_000;
    let result = format!(
        "{year:04}-{month:02}-{day:02}T{:02}:{:02}:{:02}.{:06}+00:00",
        seconds / 3600,
        seconds / 60 % 60,
        seconds % 60,
        time % 1_000_000
    );
    trace!("instant::format_utc: result={result}");
    result
}

/// Split a timestamp and convert each half.
///
/// Parameters: text - characters of the timestamp.
/// Returns: local microseconds and the offset when present, or nothing when malformed.
fn parse_parts(text: &[char]) -> Option<(i64, Option<i64>)> {
    trace!("instant::parse_parts: length={}", text.len());
    if text.len() < 7 {
        return None;
    }
    let split = separator(text)?;
    let mut days = parse_date(text.get(..split)?)?;
    let rest = text.get(split + 1..).unwrap_or_default();
    let (mut time, mut offset) = (0, None);
    if !rest.is_empty() {
        (time, offset) = parse_time(rest)?;
        if time == DAY {
            time = 0;
            days += 1;
        }
    }
    if civil(days).0 > 9999 {
        return None;
    }
    trace!("instant::parse_parts: days={days} time={time} offset={offset:?}");
    Some((days * DAY + time, offset))
}

/// Find where the date ends.
///
/// Parameters: text - at least seven characters.
/// Returns: the index of the separator, or nothing when malformed.
fn separator(text: &[char]) -> Option<usize> {
    trace!("instant::separator: length={}", text.len());
    let digit = |index: usize| text.get(index).is_some_and(char::is_ascii_digit);
    let result = if text.len() == 7 {
        7
    } else if text[4] == '-' {
        if text[5] == 'W' {
            if text.len() > 8 && text[8] == '-' {
                if text.len() == 9 {
                    return None;
                }
                // `9999-W99-01` is a week followed by a dash and an hour.
                if text.len() > 10 && digit(10) { 8 } else { 10 }
            } else {
                8
            }
        } else {
            10
        }
    } else if text[4] == 'W' {
        let end = (7..text.len()).find(|index| !digit(*index)).unwrap_or(text.len());
        match end {
            0..=8 => end,
            _ if end % 2 == 0 => 7,
            _ => 8,
        }
    } else {
        8
    };
    trace!("instant::separator: result={result}");
    Some(result)
}

/// Convert a run of digits.
///
/// Parameters: text - the characters; start - first index; count - exact number of digits.
/// Returns: their value, or nothing when one is missing or not a digit.
fn number(text: &[char], start: usize, count: usize) -> Option<i64> {
    text.get(start..start + count)?
        .iter()
        .try_fold(0, |value, character| Some(value * 10 + i64::from(character.to_digit(10)?)))
}

/// Convert a calendar or week date.
///
/// Parameters: text - the date half.
/// Returns: days since 1970, or nothing when malformed or out of range.
fn parse_date(text: &[char]) -> Option<i64> {
    trace!("instant::parse_date: length={}", text.len());
    let year = number(text, 0, 4).filter(|year| *year >= 1)?;
    let dashed = *text.get(4)? == '-';
    let dash = usize::from(dashed);
    let mut at = 4 + dash;
    let result = if *text.get(at)? == 'W' {
        let week = number(text, at + 1, 2)?;
        at += 3;
        let mut weekday = 1;
        if text.len() > at {
            if (text[at] == '-') != dashed {
                return None;
            }
            weekday = number(text, at + dash, 1)?;
            at += dash + 1;
        }
        let first = week_one(year);
        if week < 1 || !(1..=7).contains(&weekday) || first + (week - 1) * 7 >= week_one(year + 1) {
            return None;
        }
        first + (week - 1) * 7 + weekday - 1
    } else {
        let month = number(text, at, 2)?;
        at += 2;
        if (*text.get(at)? == '-') != dashed {
            return None;
        }
        let day = number(text, at + dash, 2)?;
        at += dash + 2;
        let days = days_from_civil(year, month, day);
        if !(1..=12).contains(&month) || day < 1 || civil(days) != (year, month, day) {
            return None;
        }
        days
    };
    trace!("instant::parse_date: result={result}");
    (at == text.len()).then_some(result)
}

/// Convert a time of day with an optional offset.
///
/// Parameters: text - the time half.
/// Returns: microseconds since midnight and the offset, or nothing when malformed.
fn parse_time(text: &[char]) -> Option<(i64, Option<i64>)> {
    trace!("instant::parse_time: length={}", text.len());
    let zone = text.iter().position(|character| matches!(character, '+' | '-' | 'Z'));
    let clock = clock_parts(&text[..zone.unwrap_or(text.len())], zone.is_some())?;
    let [hour, minute, second, micro] = clock;
    if hour > 24 || minute > 59 || second > 59 || (hour == 24 && clock[1..] != [0, 0, 0]) {
        return None;
    }
    let offset = match zone {
        None => None,
        Some(index) if text[index] == 'Z' => (index + 1 == text.len()).then_some(Some(0))?,
        Some(index) => {
            let [hours, minutes, seconds, micros] = clock_parts(&text[index + 1..], false)?;
            let size = total(hours, minutes, seconds, micros);
            // Python limits only the whole offset, to less than one day.
            if size >= DAY {
                return None;
            }
            Some(if text[index] == '-' { -size } else { size })
        }
    };
    trace!("instant::parse_time: clock={clock:?} offset={offset:?}");
    Some((total(hour, minute, second, micro), offset))
}

/// Add up a clock reading.
///
/// Parameters: hour, minute, second, micro - the reading.
/// Returns: microseconds.
fn total(hour: i64, minute: i64, second: i64, micro: i64) -> i64 {
    ((hour * 60 + minute) * 60 + second) * 1_000_000 + micro
}

/// Read `HH[[:]MM[[:]SS[.ffffff]]]` with the leniency of Python's own parser.
///
/// Notes that Python accepts must also load here, so its oddities are kept: a compact clock may
/// leave out the dot, and before an offset it ignores one stray character after a whole part and
/// everything after the sixth fraction digit.
///
/// Parameters: text - the characters; zoned - whether an offset follows them.
/// Returns: hours, minutes, seconds and microseconds, or nothing when malformed.
fn clock_parts(text: &[char], zoned: bool) -> Option<[i64; 4]> {
    trace!("instant::clock_parts: length={} zoned={zoned}", text.len());
    let mut result = [0; 4];
    let mut rest = text;
    let mut colons = false;
    for part in 0..3 {
        result[part] = number(rest, 0, 2)?;
        rest = &rest[2..];
        let Some(next) = rest.first() else { break };
        if part == 0 {
            colons = *next == ':';
        }
        if rest.len() == 1 {
            if !zoned || !next.is_ascii() {
                return None;
            }
            break;
        }
        match next {
            '.' | ',' if part == 2 => rest = &rest[1..],
            ':' if colons && part < 2 => rest = &rest[1..],
            _ if colons => return None,
            _ => {}
        }
        if part == 2 {
            result[3] = fraction(rest, zoned)?;
        }
    }
    trace!("instant::clock_parts: result={result:?}");
    Some(result)
}

/// Read the digits after whole seconds.
///
/// Parameters: digits - at least one character; zoned - whether an offset follows them.
/// Returns: microseconds, or nothing when malformed.
fn fraction(digits: &[char], zoned: bool) -> Option<i64> {
    trace!("instant::fraction: length={} zoned={zoned}", digits.len());
    let kept = digits.len().min(6);
    if !zoned && !digits.iter().all(char::is_ascii_digit) {
        return None;
    }
    let result = number(digits, 0, kept)? * 10_i64.pow(6 - kept as u32);
    trace!("instant::fraction: result={result}");
    Some(result)
}

/// Find the Monday starting the first ISO week of a year.
///
/// Parameters: year - ISO year.
/// Returns: days since 1970.
fn week_one(year: i64) -> i64 {
    let fourth = days_from_civil(year, 1, 4);
    fourth - (fourth + 3).rem_euclid(7)
}

/// Count days from 1970 to a calendar date.
///
/// Parameters: year, month, day - proleptic Gregorian date.
/// Returns: days since 1970-01-01.
pub fn days_from_civil(year: i64, month: i64, day: i64) -> i64 {
    let year = if month <= 2 { year - 1 } else { year };
    let era = year.div_euclid(400);
    let of_era = year.rem_euclid(400);
    let of_year = (153 * ((month + 9) % 12) + 2) / 5 + day - 1;
    era * 146_097 + of_era * 365 + of_era / 4 - of_era / 100 + of_year - 719_468
}

/// Convert days since 1970 to a calendar date.
///
/// Parameters: days - days since 1970-01-01.
/// Returns: year, month and day.
pub fn civil(days: i64) -> (i64, i64, i64) {
    let shifted = days + 719_468;
    let era = shifted.div_euclid(146_097);
    let of_era = shifted.rem_euclid(146_097);
    let year = (of_era - of_era / 1460 + of_era / 36_524 - of_era / 146_096) / 365;
    let of_year = of_era - (365 * year + year / 4 - year / 100);
    let part = (5 * of_year + 2) / 153;
    let month = if part < 10 { part + 3 } else { part - 9 };
    let day = of_year - (153 * part + 2) / 5 + 1;
    (year + era * 400 + i64::from(month <= 2), month, day)
}
