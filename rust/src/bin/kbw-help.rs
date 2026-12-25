//! Lays out one page of the hotkey help for the Python service.
//!
//! Reads a JSON request from standard input and prints the page as JSON.

use keyboard_workflows::{help, trace};
use std::process::ExitCode;

/// Run the page renderer.
///
/// Parameters: none, reads the request from stdin.
/// Returns: 0 on success, 1 when the request is invalid.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let code = match help::run() {
        Ok(()) => 0,
        Err(error) => {
            eprintln!("kbw-help: {error}");
            1
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}
