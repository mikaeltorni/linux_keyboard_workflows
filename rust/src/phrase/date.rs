//! Phrases that name a point in time.

use super::moment::{Moment, DAY};
use super::{length, words};
use crate::trace;

/// Time of day used when a phrase names only a date.
const DEFAULT_CLOCK: i64 = 9 * 60;

/// Explanation for a date that does not exist.
const INVALID: &str = "invalid date";

/// What the words read so far say.
#[derive(Debug)]
struct Reading<'a> {
    tokens: &'a [String],
    now: Moment,
    index: usize,
    date: Option<Moment>,
    clocks: Vec<i64>,
    length: Option<i64>,
    next: bool,
    this: bool,
    day: Option<i64>,
    year: Option<i64>,
}

/// Read a phrase such as `next friday 15-17`.
///
/// Parameters: phrase - what the user typed; now - the current time; current - value being
///   replaced, whose time of day is kept when the phrase names only a date.
/// Returns: start and optional end, or why the phrase was not understood.
pub fn parse(phrase: &str, now: Moment, current: Option<Moment>) -> Result<(Moment, Option<Moment>), String> {
    trace!("date::parse: phrase={phrase} now={now:?} current={current:?}");
    let tokens = words::split(phrase);
    let mut reading = Reading {
        tokens: &tokens,
        now,
        index: 0,
        date: None,
        clocks: Vec::new(),
        length: None,
        next: false,
        this: false,
        day: None,
        year: None,
    };
    while reading.index < tokens.len() {
        reading.step()?;
    }
    let result = reading.finish(current);
    trace!("date::parse: result={result:?}");
    result
}

impl Reading<'_> {
    /// Read the next word and any words that belong to it.
    ///
    /// Parameters: self - the reading, advanced past them.
    /// Returns: unit, or why the word was not understood.
    fn step(&mut self) -> Result<(), String> {
        trace!("Reading::step: self={self:?}");
        let token = self.tokens[self.index].as_str();
        let rest = &self.tokens[self.index + 1..];
        self.index += 1;
        let today = self.now.at(0);
        let ahead = |days: i64| today.plus(days * DAY).ok_or(INVALID);
        match token {
            _ if words::FILLER.contains(&token) => {}
            "next" | "ensi" | "seuraava" | "seuraavana" => self.next = true,
            "this" | "tama" | "tana" | "taman" => self.this = true,
            "today" | "tanaan" | "tanaiheen" => self.date = Some(today),
            "tonight" | "iltana" => {
                self.date = Some(today);
                self.clocks.push(20 * 60);
            }
            "tomorrow" | "tmr" | "huomenna" => self.date = Some(ahead(1)?),
            "ylihuomenna" | "overmorrow" => self.date = Some(ahead(2)?),
            "week" | "viikolla" | "viikko" if self.next => {
                self.date = Some(ahead(7)?);
                self.next = false;
            }
            "month" | "kuussa" | "kuukausi" if self.next => {
                let (year, month, day) = self.now.date();
                let (year, month) = (year + month / 12, month % 12 + 1);
                // The 31st becomes the last day of a shorter month.
                let date = (28..=day).rev().chain([day]).find_map(|day| Moment::new(year, month, day, 0));
                self.date = Some(date.ok_or(INVALID)?);
                self.next = false;
            }
            "noon" | "keskipaiva" => self.clocks.push(12 * 60),
            "midnight" | "keskiyo" => self.clocks.push(0),
            "for" | "lasting" | "kestaa" => {
                if let Some((minutes, used)) = length::leading(rest) {
                    self.length = Some(minutes);
                    self.index += used;
                }
            }
            "in" | "after" | "within" if length::leading(rest).is_some() => {
                let (minutes, used) = length::leading(rest).unwrap_or_default();
                let moment = self.now.plus(minutes).ok_or(INVALID)?;
                self.date = Some(moment);
                if moment != self.now {
                    self.clocks.push(moment.clock());
                }
                self.index += used;
            }
            "-" | "–" | "—" | "/" | "until" | "till" | "am" | "pm" => {}
            _ => {
                if let Some(weekday) = words::weekday(token) {
                    let days = if self.next && !self.this {
                        7 - today.weekday() + weekday
                    } else {
                        // Today's own name means a week from now.
                        (weekday - today.weekday() - 1).rem_euclid(7) + 1
                    };
                    self.date = Some(ahead(days)?);
                    (self.next, self.this) = (false, false);
                } else if let Some(month) = words::month(token) {
                    self.month(month)?;
                } else if !self.number(token) {
                    return Err(format!("unknown word: {token}"));
                }
            }
        }
        trace!("Reading::step: result=()");
        Ok(())
    }

    /// Read a month name together with the day before or after it.
    ///
    /// Parameters: self - the reading; month - 1 to 12.
    /// Returns: unit, or why there is no such date.
    fn month(&mut self, month: i64) -> Result<(), String> {
        trace!("Reading::month: self={self:?} month={month}");
        let day = self.day.take().or_else(|| {
            let following = self.tokens.get(self.index)?.trim_end_matches('.');
            let day = length::number(following).filter(|day| (1..=31).contains(day))?;
            self.index += 1;
            Some(day)
        });
        let day = day.ok_or("month without a day")?;
        self.date = Some(self.upcoming(month, day).ok_or(INVALID)?);
        trace!("Reading::month: result=()");
        Ok(())
    }

    /// Find a date without a year.
    ///
    /// Parameters: self - the reading; month, day - the date.
    /// Returns: that date this year, or next year when it has passed; nothing when that
    ///   year does not have it.
    fn upcoming(&self, month: i64, day: i64) -> Option<Moment> {
        trace!("Reading::upcoming: self={self:?} month={month} day={day}");
        let year = self.now.date().0;
        let date = Moment::new(year, month, day, 0)?;
        let result = if date < self.now.at(0) { Moment::new(year + 1, month, day, 0) } else { Some(date) };
        trace!("Reading::upcoming: result={result:?}");
        result
    }

    /// Read a date in digits, a clock time, a day of the month or a year.
    ///
    /// Parameters: self - the reading; token - the word.
    /// Returns: whether it was one of them.
    fn number(&mut self, token: &str) -> bool {
        trace!("Reading::number: self={self:?} token={token}");
        let time_like = token
            .split_once(['.', ':'])
            .is_some_and(|(hour, minute)| hour.len() <= 2 && minute.len() == 2 && length::number(minute).is_some());
        if let Some(date) = self.digits(token).filter(|_| !time_like) {
            self.date = Some(date);
            trace!("Reading::number: date={date:?}");
            return true;
        }
        let half = self.tokens.get(self.index).map(String::as_str).filter(|next| matches!(*next, "am" | "pm"));
        if let Some(clock) = length::clock(token, half.unwrap_or_default()) {
            self.clocks.push(clock);
            self.index += usize::from(half.is_some());
            trace!("Reading::number: clock={clock}");
            return true;
        }
        let result = match length::number(token) {
            Some(day @ 1..=31) => {
                self.day = Some(day);
                true
            }
            Some(year @ 1000..=9999) => {
                self.year = Some(year);
                true
            }
            _ => false,
        };
        trace!("Reading::number: result={result}");
        result
    }

    /// Read `2026-09-01`, `1.9.`, `1.9.2026` or `1/9/26`.
    ///
    /// Parameters: self - the reading; token - the word.
    /// Returns: the date, or nothing when it is none.
    fn digits(&self, token: &str) -> Option<Moment> {
        trace!("Reading::digits: self={self:?} token={token}");
        let numbers = |parts: &[&str]| parts.iter().map(|part| length::number(part)).collect::<Option<Vec<_>>>();
        if token.contains('-') {
            let parts = numbers(&token.split('-').collect::<Vec<_>>())?;
            let [year, month, day] = parts[..] else { return None };
            return Moment::new(year, month, day, 0);
        }
        let parts: Vec<&str> = token.strip_suffix('.').unwrap_or(token).split(['.', '/']).collect();
        if parts.iter().take(2).any(|part| part.len() > 2) {
            return None;
        }
        let result = match (numbers(&parts)?.as_slice(), parts.last()?.len()) {
            (&[day, month], _) => self.upcoming(month, day),
            (&[day, month, year], 2..=4) => {
                Moment::new(if year < 100 { year + 2000 } else { year }, month, day, 0)
            }
            _ => None,
        };
        trace!("Reading::digits: result={result:?}");
        result
    }

    /// Combine everything that was read.
    ///
    /// Parameters: self - the finished reading; current - value being replaced.
    /// Returns: start and optional end, or what is missing.
    fn finish(self, current: Option<Moment>) -> Result<(Moment, Option<Moment>), String> {
        trace!("Reading::finish: self={self:?} current={current:?}");
        if self.day.is_some() {
            return Err("day without a month".into());
        }
        let mut date = self.date;
        if let (Some(value), Some(year)) = (date, self.year) {
            let (_, month, day) = value.date();
            date = Some(Moment::new(year, month, day, value.clock()).ok_or(INVALID)?);
        }
        if date.is_none() && self.clocks.is_empty() {
            return Err("no date or time found".into());
        }
        let today = self.now.at(0);
        let date = date.unwrap_or(today).at(0);
        let start = match self.clocks.first() {
            Some(clock) => {
                let start = date.at(*clock);
                let named = |token: &String| words::weekday(token).is_some() || matches!(token.as_str(), "today" | "tanaan");
                // A bare time that has passed means tomorrow.
                let passed = date == today && start <= self.now && self.tokens.len() <= 3;
                if passed && !self.tokens.iter().any(named) { start.plus(DAY).ok_or(INVALID)? } else { start }
            }
            None => date.at(current.map_or(DEFAULT_CLOCK, Moment::clock)),
        };
        let end = match (self.clocks.get(1), self.length) {
            (Some(clock), _) if start.at(*clock) > start => Some(start.at(*clock)),
            (Some(clock), _) => Some(start.at(*clock).plus(DAY).ok_or(INVALID)?),
            (None, Some(minutes)) => Some(start.plus(minutes).ok_or(INVALID)?),
            (None, None) => None,
        };
        trace!("Reading::finish: start={start:?} end={end:?}");
        Ok((start, end))
    }
}
