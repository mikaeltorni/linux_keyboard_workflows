//! Dates, times and lengths typed in English or Finnish.

pub mod date;
pub mod length;
pub mod moment;
mod words;

use crate::trace;
use moment::Moment;

/// Resolve a deadline phrase such as `next monday`.
///
/// Parameters: phrase - what the user typed.
/// Returns: the time with its local UTC offset, or nothing when it is not understood.
pub fn deadline(phrase: &str) -> Option<String> {
    trace!("phrase::deadline: phrase={phrase}");
    let result = date::parse(phrase, Moment::now()?, None).ok().and_then(|(start, _)| start.zoned_text());
    trace!("phrase::deadline: result={result:?}");
    result
}
