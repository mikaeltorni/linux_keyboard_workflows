//! Shows background jobs in the desktop taskbar for the Python service.

use keyboard_workflows::{indicator, trace};
use std::process::ExitCode;

/// Run the taskbar item.
///
/// Parameters: none, reads commands from stdin.
/// Returns: 0 when the service ended it, 1 when the session bus failed.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let code = match indicator::run() {
        Ok(()) => 0,
        Err(error) => {
            eprintln!("kbw-job-indicator: {error}");
            1
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}
