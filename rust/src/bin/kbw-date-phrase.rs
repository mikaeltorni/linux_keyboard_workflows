//! Reads one date, time or length phrase for the Python service.
//!
//! The request is `{"phrase", "now", "current", "length"}` on standard input. The answer has
//! `start` and `end`, `minutes`, or the reason in `error`.

use keyboard_workflows::phrase::{date, length, moment::Moment};
use keyboard_workflows::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::process::ExitCode;

/// One phrase to read.
#[derive(Debug, Deserialize)]
struct Request {
    phrase: String,
    now: String,
    current: Option<String>,
    /// The phrase names a length instead of a point in time.
    length: bool,
}

/// Answer the request on standard input.
///
/// Parameters: none.
/// Returns: 0 on success, 1 with a message when the request is invalid.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let code = match answer() {
        Ok(reply) => {
            println!("{reply}");
            0
        }
        Err(message) => {
            eprintln!("{message}");
            1
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}

/// Read and answer one request.
///
/// Parameters: none, reads standard input.
/// Returns: the answer, or why the request is invalid.
fn answer() -> Result<Value, String> {
    trace!("answer: parameters=none");
    let request: Request =
        serde_json::from_reader(std::io::stdin().lock()).map_err(|error| format!("invalid request: {error}"))?;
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
    trace!("answer: result={result}");
    Ok(result)
}
