//! Scores note texts for the Python service: closest matches and duplicate groups.
//!
//! Reads a JSON request from standard input and prints a JSON reply.

use keyboard_workflows::{similar, trace};
use std::process::ExitCode;

/// Run the scan.
///
/// Parameters: none, reads the request from stdin.
/// Returns: 0 on success, 1 when the request is invalid.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let code = match similar::run() {
        Ok(()) => 0,
        Err(error) => {
            eprintln!("kbw-similar: {error}");
            1
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}
