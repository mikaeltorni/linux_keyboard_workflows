//! Local wall-clock times in whole minutes.

use crate::notes::instant;
use crate::trace;

/// Minutes of one day.
pub const DAY: i64 = 1440;

/// A local time, counted in minutes since 1970 without a time zone.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Moment(i64);

impl Moment {
    /// Build a time from calendar parts.
    ///
    /// Parameters: year, month, day - the date; minutes - time of day.
    /// Returns: the time, or nothing when that date does not exist.
    pub fn new(year: i64, month: i64, day: i64, minutes: i64) -> Option<Self> {
        trace!("Moment::new: year={year} month={month} day={day} minutes={minutes}");
        if !(1..=9999).contains(&year) {
            return None;
        }
        let days = instant::days_from_civil(year, month, day);
        let result = (instant::civil(days) == (year, month, day)).then_some(Self(days * DAY + minutes));
        trace!("Moment::new: result={result:?}");
        result
    }

    /// Read `YYYY-MM-DDTHH:MM`.
    ///
    /// Parameters: text - a local time; anything after the minutes is ignored.
    /// Returns: the time, or nothing when it is malformed.
    pub fn parse(text: &str) -> Option<Self> {
        trace!("Moment::parse: text={text}");
        let part = |start: usize, end: usize| text.get(start..end)?.parse::<i64>().ok();
        let minutes = part(11, 13)? * 60 + part(14, 16)?;
        let result = Self::new(part(0, 4)?, part(5, 7)?, part(8, 10)?, minutes);
        trace!("Moment::parse: result={result:?}");
        result
    }

    /// Read the local clock.
    ///
    /// Parameters: none.
    /// Returns: the current local time, or nothing when the clock is unusable.
    pub fn now() -> Option<Self> {
        trace!("Moment::now: parameters=none");
        let mut seconds = 0;
        // SAFETY: both calls only write to the values passed here.
        let parts = unsafe {
            let mut parts = std::mem::zeroed::<libc::tm>();
            libc::time(&mut seconds);
            if libc::localtime_r(&seconds, &mut parts).is_null() {
                return None;
            }
            parts
        };
        let result = Self::new(
            i64::from(parts.tm_year) + 1900,
            i64::from(parts.tm_mon) + 1,
            i64::from(parts.tm_mday),
            i64::from(parts.tm_hour * 60 + parts.tm_min),
        );
        trace!("Moment::now: result={result:?}");
        result
    }

    /// Return the calendar date.
    ///
    /// Parameters: self - the time.
    /// Returns: year, month and day.
    pub fn date(self) -> (i64, i64, i64) {
        trace!("Moment::date: self={self:?}");
        let result = instant::civil(self.0.div_euclid(DAY));
        trace!("Moment::date: result={result:?}");
        result
    }

    /// Return the time of day.
    ///
    /// Parameters: self - the time.
    /// Returns: minutes since midnight.
    pub fn clock(self) -> i64 {
        trace!("Moment::clock: self={self:?}");
        let result = self.0.rem_euclid(DAY);
        trace!("Moment::clock: result={result}");
        result
    }

    /// Return the day of the week.
    ///
    /// Parameters: self - the time.
    /// Returns: 0 for Monday to 6 for Sunday.
    pub fn weekday(self) -> i64 {
        trace!("Moment::weekday: self={self:?}");
        // 1970-01-01 was a Thursday.
        let result = (self.0.div_euclid(DAY) + 3).rem_euclid(7);
        trace!("Moment::weekday: result={result}");
        result
    }

    /// Change the time of day.
    ///
    /// Parameters: self - the time; minutes - minutes since midnight.
    /// Returns: that time on the same day.
    pub fn at(self, minutes: i64) -> Self {
        trace!("Moment::at: self={self:?} minutes={minutes}");
        let result = Self(self.0 - self.clock() + minutes);
        trace!("Moment::at: result={result:?}");
        result
    }

    /// Move forward.
    ///
    /// Parameters: self - the time; minutes - how far.
    /// Returns: the later time, or nothing after the year 9999.
    pub fn plus(self, minutes: i64) -> Option<Self> {
        trace!("Moment::plus: self={self:?} minutes={minutes}");
        let result = self.0.checked_add(minutes).map(Self);
        let result = result.filter(|moment| moment.0 < instant::days_from_civil(10_000, 1, 1) * DAY);
        trace!("Moment::plus: result={result:?}");
        result
    }

    /// Write the time as `YYYY-MM-DDTHH:MM`.
    ///
    /// Parameters: self - the time.
    /// Returns: the text.
    pub fn text(self) -> String {
        trace!("Moment::text: self={self:?}");
        let ((year, month, day), clock) = (self.date(), self.clock());
        let result = format!("{year:04}-{month:02}-{day:02}T{:02}:{:02}", clock / 60, clock % 60);
        trace!("Moment::text: result={result}");
        result
    }

    /// Write the time with the UTC offset that applies locally on that date.
    ///
    /// Parameters: self - the time.
    /// Returns: text such as `2030-01-02T09:30+02:00`, or nothing when it has no offset.
    pub fn zoned_text(self) -> Option<String> {
        trace!("Moment::zoned_text: self={self:?}");
        let ((year, month, day), clock) = (self.date(), self.clock());
        // SAFETY: `mktime` reads and normalizes only the value passed here.
        let offset = unsafe {
            let mut parts = std::mem::zeroed::<libc::tm>();
            parts.tm_year = i32::try_from(year - 1900).ok()?;
            parts.tm_mon = i32::try_from(month - 1).ok()?;
            parts.tm_mday = i32::try_from(day).ok()?;
            parts.tm_hour = i32::try_from(clock / 60).ok()?;
            parts.tm_min = i32::try_from(clock % 60).ok()?;
            parts.tm_isdst = -1;
            libc::mktime(&mut parts);
            parts.tm_gmtoff / 60
        };
        let sign = if offset < 0 { '-' } else { '+' };
        let offset = offset.abs();
        let result = Some(format!("{}{sign}{:02}:{:02}", self.text(), offset / 60, offset % 60));
        trace!("Moment::zoned_text: result={result:?}");
        result
    }
}
