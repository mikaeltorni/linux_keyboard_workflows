//! Dates, times and lengths typed in English or Finnish.

pub mod date;
pub mod length;
pub mod moment;
mod words;

use crate::trace;
use moment::Moment;
use serde::Deserialize;
use serde_json::{json, Value};

/// One phrase to read, from the Python service.
#[derive(Debug, Deserialize)]
pub struct Request {
    phrase: String,
    now: String,
    current: Option<String>,
    /// The phrase names a length instead of a point in time.
    length: bool,
}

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

/// Read one phrase.
///
/// Parameters: request - phrase, the current time and the value it replaces.
/// Returns: `start` and `end`, `minutes`, or the reason in `error`; an unusable current time is an error.
pub fn answer(request: &Request) -> Result<Value, String> {
    trace!("phrase::answer: request={request:?}");
    let now = Moment::parse(&request.now).ok_or("invalid current time")?;
    let current = request.current.as_deref().and_then(Moment::parse);
    let result = if request.length {
        match length::parse(&request.phrase) {
            Some(minutes) => json!({"minutes": minutes}),
            None => json!({"error": "no duration found"}),
        }
    } else {
        match date::parse(&request.phrase, now, current) {
            Ok((start, end)) => json!({"start": start.text(), "end": end.map(Moment::text)}),
            Err(error) => json!({"error": error}),
        }
    };
    trace!("phrase::answer: result={result}");
    Ok(result)
}
