//! Opens kitty terminals for the `ki`, `km` and `ks` hotkeys.
//!
//! The name it is started by selects the mode: `kitty-single-launcher`,
//! `kitty-multi-launcher` or `kitty-split-launcher`.

use keyboard_workflows::launcher;
use std::process::ExitCode;

/// Run the launcher selected by the program name.
///
/// Parameters: none; reads the process arguments.
/// Returns: 0 on success, 1 when no terminal opened, 2 for invalid arguments.
fn main() -> ExitCode {
    let mut arguments = std::env::args_os();
    let program = arguments.next().unwrap_or_default();
    keyboard_workflows::trace!("main: program={}", program.display());
    let code = launcher::run(&program, arguments);
    keyboard_workflows::trace!("main: code={code}");
    ExitCode::from(code)
}
