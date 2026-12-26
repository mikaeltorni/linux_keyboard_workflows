//! The activity graph: one square per day, one column per week, newest week first.

use crate::notes::instant::{civil, days_from_civil};
use crate::trace;
use serde::Deserialize;
use std::collections::HashMap;

/// Activity of each day, by date such as `2026-12-26`.
type Counts = HashMap<String, i128>;

const CAPTIONS: [&str; 7] = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
/// Width of the painted square: stars, commits and tokens.
const CELL_WIDTH: usize = 13;
const TOKEN_WIDTH: usize = 5;
const LOSS_WIDTH: usize = 4;
const CELL_COLOR: &str = "7fd4ff";
const NO_TIMER_COLOR: &str = "f5f5f5";
/// Opacity of an idle day, the least busy active day and the busiest day.
const IDLE: i128 = 4600;
const ACTIVE: i128 = 12_000;
const OPAQUE: i128 = 65_535;

// Private characters that tell the overlay how to paint what follows.
const CELL: char = '\u{e02c}';
const FILL: char = '\u{e03c}';
const TIMER: char = '\u{e095}';
const BADGE: char = '\u{e009}';
const BADGE_END: char = '\u{e006}';
const LOSS: char = '\u{e026}';
const LOSS_END: char = '\u{e027}';

/// Working time of one day.
#[derive(Debug, Deserialize)]
struct Timer {
    label: String,
    color: String,
    seconds: i128,
    estimated: bool,
}

/// A request for the graph of one project.
#[derive(Debug, Deserialize)]
#[serde(default)]
pub struct Graph {
    days: Counts,
    stars: Counts,
    /// Tokens, or nothing when the project does not report them.
    tokens: Option<Counts>,
    losses: Counts,
    timers: HashMap<String, Timer>,
    weeks: i64,
    end: String,
}

impl Default for Graph {
    /// Describe an empty graph.
    ///
    /// Parameters: none.
    /// Returns: a graph without weeks.
    fn default() -> Self {
        trace!("Graph::default: parameters=none");
        let result = Self {
            days: Counts::new(),
            stars: Counts::new(),
            tokens: None,
            losses: Counts::new(),
            timers: HashMap::new(),
            weeks: 0,
            end: String::new(),
        };
        trace!("Graph::default: result={result:?}");
        result
    }
}

/// The days that the graph shows, counted from 1970.
#[derive(Debug)]
struct Calendar {
    sunday: i64,
    end: i64,
    weeks: i64,
}

impl Calendar {
    /// Find the weeks to show.
    ///
    /// Parameters: end - last day as text; weeks - number of columns.
    /// Returns: the calendar, or why the date is unusable.
    fn new(end: &str, weeks: i64) -> Result<Self, String> {
        trace!("Calendar::new: end={end} weeks={weeks}");
        let parts: Vec<i64> = end.split('-').filter_map(|part| part.parse().ok()).collect();
        let [year, month, day] = parts[..] else {
            return Err(format!("invalid date: {end}"));
        };
        let end = days_from_civil(year, month, day);
        // 1970-01-01 was a Thursday.
        let result = Self { sunday: end - (end + 4).rem_euclid(7), end, weeks };
        trace!("Calendar::new: result={result:?}");
        Ok(result)
    }

    /// Find the day of one square.
    ///
    /// Parameters: self - calendar; column - weeks back; row - days after Sunday.
    /// Returns: the day, or nothing when it has not come yet.
    fn day(&self, column: i64, row: i64) -> Option<String> {
        trace!("Calendar::day: column={column} row={row}");
        let number = self.sunday - column * 7 + row;
        let result = (number <= self.end).then(|| {
            let (year, month, day) = civil(number);
            format!("{year:04}-{month:02}-{day:02}")
        });
        trace!("Calendar::day: result={result:?}");
        result
    }

    /// Find the ISO week number of a column. Its Monday decides.
    ///
    /// Parameters: self - calendar; column - weeks back.
    /// Returns: the week number.
    fn week(&self, column: i64) -> i64 {
        trace!("Calendar::week: column={column}");
        let thursday = self.sunday - column * 7 + 4;
        let result = (thursday - days_from_civil(civil(thursday).0, 1, 1)) / 7 + 1;
        trace!("Calendar::week: result={result}");
        result
    }

    /// Add up each week.
    ///
    /// Parameters: self - calendar; amount - reads the amount of one day.
    /// Returns: weekly sums, newest first. Negative amounts count as zero.
    fn totals(&self, amount: impl Fn(&str) -> i128) -> Vec<i128> {
        trace!("Calendar::totals: weeks={}", self.weeks);
        let week = |column| (0..7).filter_map(|row| self.day(column, row)).map(|day| amount(&day).max(0)).sum();
        let result = (0..self.weeks).map(week).collect();
        trace!("Calendar::totals: result={result:?}");
        result
    }
}

impl Graph {
    /// Draw the graph.
    ///
    /// Parameters: self - request.
    /// Returns: a line of week captions and seven weekday lines, or no lines without weeks.
    pub fn lines(&self) -> Result<Vec<String>, String> {
        trace!("Graph::lines: weeks={} end={}", self.weeks, self.end);
        if self.weeks <= 0 {
            trace!("Graph::lines: result=0");
            return Ok(Vec::new());
        }
        let calendar = Calendar::new(&self.end, self.weeks)?;
        let tokens = calendar.totals(|day| self.tokens.as_ref().map_or(0, |counts| count(counts, day)));
        let seconds = calendar.totals(|day| self.timers.get(day).map_or(0, |timer| timer.seconds));
        let peak = (0..self.weeks)
            .flat_map(|column| (0..7).map(move |row| (column, row)))
            .filter_map(|(column, row)| calendar.day(column, row))
            .map(|day| count(&self.days, &day))
            .max()
            .unwrap_or(0);
        let mut result = vec![self.header(&calendar, &tokens, &seconds)];
        for (row, caption) in (0..).zip(CAPTIONS) {
            let mut line = caption.to_owned();
            for column in 0..self.weeks {
                let index = column as usize;
                line.push(' ');
                line += &self.square(
                    calendar.day(column, row).as_deref(),
                    peak,
                    fill(&tokens, index, row),
                    fill(&seconds, index, row),
                );
            }
            result.push(line);
        }
        trace!("Graph::lines: result={}", result.len());
        Ok(result)
    }

    /// Write the captions above the weeks.
    ///
    /// Parameters: self - request; calendar - weeks to show; tokens, seconds - weekly sums.
    /// Returns: the line.
    fn header(&self, calendar: &Calendar, tokens: &[i128], seconds: &[i128]) -> String {
        trace!("Graph::header: weeks={}", tokens.len());
        let width = CELL_WIDTH + self.timer_width() + if self.losses.is_empty() { 0 } else { LOSS_WIDTH };
        let timed = seconds.iter().any(|&total| total > 0);
        let estimates = calendar.totals(|day| {
            self.timers.get(day).is_some_and(|timer| timer.seconds != 0 && timer.estimated).into()
        });
        let mut result = " ".repeat(3);
        for (column, (&tokens, &seconds)) in tokens.iter().zip(seconds).enumerate() {
            let used = match &self.tokens {
                None => String::new(),
                Some(_) if tokens == 0 => "   0K".to_owned(),
                Some(_) => short(tokens),
            };
            let mut caption = format!("    {}{used:5}", centered(&calendar.week(column as i64).to_string()));
            if timed {
                let words: Vec<&str> = caption.split_whitespace().collect();
                caption = format!("{}  {}", words.join("  "), duration(seconds, estimates[column] > 0));
            }
            result += &format!(" {caption:width$}");
        }
        trace!("Graph::header: result={result}");
        result
    }

    /// Draw one day: removed stars, the painted square and working time.
    ///
    /// Parameters: self - request; day - date, or nothing when it has not come yet;
    /// peak - commits of the busiest day; used, timed - filled part of the weekly meters.
    /// Returns: the text with its paint marks.
    fn square(&self, day: Option<&str>, peak: i128, used: f64, timed: f64) -> String {
        trace!("Graph::square: day={day:?} peak={peak} used={used} timed={timed}");
        let read = |counts: &Counts| day.map_or(0, |day| count(counts, day));
        let mut result = String::new();
        if !self.losses.is_empty() {
            result += &lost_stars(read(&self.losses));
        }
        let metered = self.tokens.as_ref().filter(|tokens| !tokens.is_empty());
        let label = label(read(&self.days), read(&self.stars), metered.map_or(0, read));
        let opacity = if day.is_some() { opacity(read(&self.days), peak) } else { 0 };
        result += &match metered {
            Some(_) => token(CELL_COLOR, opacity, &label, Some(used)),
            None if day.is_none() => label,
            None => token(CELL_COLOR, opacity, &label, None),
        };
        if !self.timers.is_empty() {
            let timer = day.and_then(|day| self.timers.get(day));
            result += &working_time(timer, self.timer_width(), timed);
        }
        trace!("Graph::square: result={result}");
        result
    }

    /// Find the room that working times need. Every day gets the same.
    ///
    /// Parameters: self - request.
    /// Returns: the width with its gap, or zero without working times.
    fn timer_width(&self) -> usize {
        trace!("Graph::timer_width: timers={}", self.timers.len());
        let widest = self.timers.values().map(|timer| timer.label.chars().count()).max();
        let result = widest.map_or(0, |width| 1 + width.max(TOKEN_WIDTH));
        trace!("Graph::timer_width: result={result}");
        result
    }
}

/// Read the amount of one day.
///
/// Parameters: counts - amounts by date; day - date.
/// Returns: the amount, never below zero.
fn count(counts: &Counts, day: &str) -> i128 {
    trace!("graph::count: day={day}");
    let result = counts.get(day).copied().unwrap_or(0).max(0);
    trace!("graph::count: result={result}");
    result
}

/// Find how much of a weekly meter lies in one row. Meters fill from Saturday up.
///
/// Parameters: totals - weekly sums; column - week; row - days after Sunday.
/// Returns: a part from zero to one, measured against the busiest week.
fn fill(totals: &[i128], column: usize, row: i64) -> f64 {
    trace!("graph::fill: column={column} row={row}");
    let peak = totals.iter().copied().max().unwrap_or(0);
    let result = if peak == 0 {
        0.0
    } else {
        (totals[column] as f64 / peak as f64 * 7.0 - (6 - row) as f64).clamp(0.0, 1.0)
    };
    trace!("graph::fill: result={result}");
    result
}

/// Choose how strongly to paint a day.
///
/// Parameters: commits - commits of the day; peak - commits of the busiest day.
/// Returns: the opacity. An idle day stays faintly visible.
fn opacity(commits: i128, peak: i128) -> i128 {
    trace!("graph::opacity: commits={commits} peak={peak}");
    let peak = peak.max(commits);
    let result = if commits <= 0 { IDLE } else { ACTIVE + (commits * (OPAQUE - ACTIVE) + peak / 2) / peak };
    trace!("graph::opacity: result={result}");
    result
}

/// Write the text inside a square.
///
/// Parameters: commits, stars, tokens - amounts of the day.
/// Returns: text of a fixed width, blank for an idle day.
fn label(commits: i128, stars: i128, tokens: i128) -> String {
    trace!("graph::label: commits={commits} stars={stars} tokens={tokens}");
    let commits = match commits {
        ..=0 => String::new(),
        1..=999 => commits.to_string(),
        _ => "99+".to_owned(),
    };
    let stars = match stars {
        ..=0 => String::new(),
        1..=99 => format!("★{stars}"),
        _ => "★+".to_owned(),
    };
    let result = format!(" {stars:3}{}{}", centered(&commits), short(tokens));
    trace!("graph::label: result={result}");
    result
}

/// Center a number. A short number leans left of the middle.
///
/// Parameters: text - at most three digits.
/// Returns: text of a fixed width with a blank after it.
fn centered(text: &str) -> String {
    trace!("graph::centered: text={text}");
    let before = 3usize.saturating_sub(text.len()).div_ceil(2);
    let result = format!("{:4}", " ".repeat(before) + text);
    trace!("graph::centered: result={result}");
    result
}

/// Shorten a token count, such as `6.7M`.
///
/// Parameters: amount - tokens.
/// Returns: text of a fixed width, blank for zero.
fn short(amount: i128) -> String {
    trace!("graph::short: amount={amount}");
    let mut scaled = amount.max(0) as f64;
    let mut index = 0;
    while scaled >= 999.5 && index < 5 {
        scaled /= 1000.0;
        index += 1;
    }
    let digits = usize::from(index > 0 && scaled < 9.95);
    let result = if amount <= 0 {
        " ".repeat(TOKEN_WIDTH)
    } else if scaled >= 999.5 {
        ">999P".to_owned()
    } else {
        format!("{:>5}", format!(" {scaled:.digits$}{}", ["", "K", "M", "B", "T", "P"][index]))
    };
    trace!("graph::short: result={result}");
    result
}

/// Write the working time of a week.
///
/// Parameters: seconds - time; estimated - whether part of it is a guess.
/// Returns: the text, with `~` before a guess.
fn duration(seconds: i128, estimated: bool) -> String {
    trace!("graph::duration: seconds={seconds} estimated={estimated}");
    let (hours, minutes) = (seconds / 3600, seconds / 60 % 60);
    let time = if hours > 0 {
        format!("{hours}h{minutes:02}m")
    } else if minutes > 0 {
        format!("{minutes}:{:02}", seconds % 60)
    } else {
        format!("{seconds}s")
    };
    let result = if estimated { format!("~{time}") } else { time };
    trace!("graph::duration: result={result}");
    result
}

/// Mark text as a painted square.
///
/// Parameters: color - six hex digits; opacity - paint strength; text - contents;
/// fill - filled part of the meter behind it, if it has one.
/// Returns: the text of a fixed width after its marks.
fn token(color: &str, opacity: i128, text: &str, fill: Option<f64>) -> String {
    trace!("graph::token: color={color} opacity={opacity} text={text} fill={fill:?}");
    let meter = fill.map_or(String::new(), |fill| {
        // A tiny amount must stay visible.
        let level = if fill > 0.0 { (fill * 65535.0).round_ties_even().max(1.0) } else { 0.0 };
        format!("{FILL}{level:05}")
    });
    let result = format!("{meter}{CELL}{color}{opacity:05}{text:CELL_WIDTH$}");
    trace!("graph::token: result={result}");
    result
}

/// Write the stars that a day lost.
///
/// Parameters: count - removed stars.
/// Returns: red text of a fixed width, blank for none.
fn lost_stars(count: i128) -> String {
    trace!("graph::lost_stars: count={count}");
    let result = match count {
        0 => " ".repeat(LOSS_WIDTH),
        1..=99 => format!("{LOSS}★{count}{LOSS_END}{}", " ".repeat(if count < 10 { 2 } else { 1 })),
        _ => format!("{LOSS}★+{LOSS_END}  "),
    };
    trace!("graph::lost_stars: result={result}");
    result
}

/// Write the working time of a day.
///
/// Parameters: timer - time, or nothing; width - room for it; fill - filled part of the meter.
/// Returns: text of a fixed width with its paint marks.
fn working_time(timer: Option<&Timer>, width: usize, fill: f64) -> String {
    trace!("graph::working_time: timer={timer:?} width={width} fill={fill}");
    let (label, color) = timer.map_or(("", NO_TIMER_COLOR), |timer| (&timer.label, &timer.color));
    // The meter covers the start of the label.
    let covered = if fill > 0.0 { TOKEN_WIDTH } else { 0 };
    let split = label.char_indices().nth(covered).map_or(label.len(), |(index, _)| index);
    let (start, rest) = label.split_at(split);
    let mut result = " ".to_owned();
    if covered > 0 {
        result += &format!("{TIMER}{}", token(color, 0, start, Some(fill)));
    }
    if !rest.is_empty() {
        result += &format!("{BADGE}{color}{rest}{BADGE_END}");
    }
    result += &" ".repeat(width.saturating_sub(covered + rest.chars().count() + 1));
    trace!("graph::working_time: result={result}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A busier day is painted stronger, and an idle day stays visible.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn paints_by_share_of_the_busiest_day() {
        trace!("paints_by_share_of_the_busiest_day: parameters=none");
        let shades: Vec<i128> = (0..=10).map(|commits| opacity(commits, 10)).collect();
        assert!(shades.windows(2).all(|pair| pair[0] < pair[1]), "{shades:?}");
        assert_eq!((shades[0], shades[10]), (IDLE, OPAQUE));
        assert!(shades[1] - shades[0] > 5000 && (shades[5] - (ACTIVE + OPAQUE) / 2).abs() <= 1);
        assert_eq!((opacity(3, 0), opacity(-5, 10)), (OPAQUE, IDLE));
        trace!("paints_by_share_of_the_busiest_day: result=()");
    }

    /// Every label has the same width and never cuts digits.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn labels_keep_their_width() {
        trace!("labels_keep_their_width: parameters=none");
        let cases = [
            ((9, 0, 0), "     9       "),
            ((12, 0, 0), "     12      "),
            ((120, 0, 0), "    120      "),
            ((1000, 0, 0), "    99+      "),
            ((4, 1, 0), " ★1  4       "),
            ((4, 12, 0), " ★12 4       "),
            ((0, 100, 0), " ★+          "),
            ((4, 0, 6_700_000), "     4   6.7M"),
            ((0, 0, 1_200), "         1.2K"),
            ((0, 0, 0), "             "),
        ];
        for ((commits, stars, tokens), expected) in cases {
            assert_eq!(label(commits, stars, tokens), expected);
        }
        for (amount, expected) in [(1, "    1"), (999, "  999"), (999_500, " 1.0M"), (10i128.pow(22), ">999P")] {
            assert_eq!(short(amount), expected);
        }
        trace!("labels_keep_their_width: result=()");
    }

    /// Weeks start on Sunday, run back in time and hide days to come.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn walks_weeks_back_from_today() {
        trace!("walks_weeks_back_from_today: parameters=none");
        // A Wednesday.
        let calendar = Calendar::new("2026-09-09", 13).unwrap();
        assert_eq!(calendar.day(0, 0).as_deref(), Some("2026-09-06"));
        assert_eq!(calendar.day(12, 0).as_deref(), Some("2026-06-14"));
        assert_eq!((calendar.day(0, 3).as_deref(), calendar.day(0, 4)), (Some("2026-09-09"), None));
        assert_eq!([0, 1, 2].map(|column| calendar.week(column)), [37, 36, 35]);
        let sunday = Calendar::new("2026-09-06", 1).unwrap();
        assert_eq!((sunday.day(0, 0).as_deref(), sunday.day(0, 1), sunday.week(0)), (Some("2026-09-06"), None, 37));
        assert_eq!(Calendar::new("2021-01-02", 1).unwrap().week(0), 53);
        assert!(Calendar::new("soon", 1).is_err());
        trace!("walks_weeks_back_from_today: result=()");
    }

    /// Weekly meters fill from the bottom row, and days to come never count.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn fills_weekly_meters_from_the_bottom() {
        trace!("fills_weekly_meters_from_the_bottom: parameters=none");
        let used = Counts::from(
            [("2026-09-06", 400), ("2026-09-09", 600), ("2026-09-10", 9000), ("2026-08-30", 100), ("bad", 9)]
                .map(|(day, amount)| (day.to_owned(), amount)),
        );
        let totals = Calendar::new("2026-09-09", 3).unwrap().totals(|day| count(&used, day));
        assert_eq!(totals, [1000, 100, 0]);
        let sums = [0, 1, 2].map(|column| (0..7).map(|row| fill(&totals, column, row)).sum::<f64>());
        assert!((sums[0] - 7.0).abs() < 1e-9 && (sums[1] - 0.7).abs() < 1e-9 && sums[2] == 0.0, "{sums:?}");
        assert!(fill(&totals, 1, 6) > 0.0 && fill(&totals, 1, 5) == 0.0);
        assert_eq!(fill(&[0, 0], 0, 6), 0.0);
        trace!("fills_weekly_meters_from_the_bottom: result=()");
    }

    /// Only days inside the window count, and stars or tokens never change the paint.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn draws_only_visible_days() {
        trace!("draws_only_visible_days: parameters=none");
        let counts = |rows: &[(&str, i128)]| rows.iter().map(|(day, amount)| ((*day).to_owned(), *amount)).collect::<Counts>();
        let mut graph = Graph { weeks: 1, end: "2026-09-09".to_owned(), ..Graph::default() };
        graph.days = counts(&[("2026-09-07", 2), ("2026-09-08", 10), ("2026-09-10", 99), ("2020-01-01", 50), ("bad", 9)]);
        let plain = graph.lines().unwrap();
        assert_eq!(plain[0], "         37      ");
        assert_eq!(plain[2], format!("Mon {CELL}{CELL_COLOR}22707     2       "));
        assert_eq!(plain[3], format!("Tue {CELL}{CELL_COLOR}65535     10      "));
        assert_eq!(plain[5], format!("Thu {}", " ".repeat(CELL_WIDTH)));
        graph.stars = counts(&[("2026-09-07", 100)]);
        graph.losses = counts(&[("2026-09-07", 12)]);
        assert_eq!(
            graph.lines().unwrap()[2],
            format!("Mon {LOSS}★12{LOSS_END} {CELL}{CELL_COLOR}22707 ★+  2       ")
        );
        graph.weeks = 0;
        assert!(graph.lines().unwrap().is_empty());
        trace!("draws_only_visible_days: result=()");
    }
}
