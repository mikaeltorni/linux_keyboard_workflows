//! Settings helper called by `install.sh`.

use keyboard_workflows::setup;
use std::process::ExitCode;

/// Run one settings command.
///
/// Parameters: none, reads the process arguments.
/// Returns: 0 on success, 1 on failure, 2 for invalid arguments, 130 when cancelled.
fn main() -> ExitCode {
    let arguments: Vec<String> = std::env::args_os()
        .skip(1)
        .map(|value| value.to_string_lossy().into_owned())
        .collect();
    keyboard_workflows::trace!("main: arguments={arguments:?}");
    let code = setup::run(&arguments);
    keyboard_workflows::trace!("main: code={code}");
    ExitCode::from(code)
}
