//! `pa`: runs converted commands natively and hands every other one to Python.

use keyboard_workflows::{archive, python_app, trace};
use std::ffi::OsString;
use std::process::ExitCode;

/// Run the requested command.
///
/// Parameters: none; reads the process arguments.
/// Returns: the command's exit status.
fn main() -> ExitCode {
    let arguments: Vec<OsString> = std::env::args_os().skip(1).collect();
    trace!("main: argument_count={}", arguments.len());
    // Options such as --help, and invalid extra arguments, belong to the Python
    // parser, which owns the usage text of the whole command.
    let result = match arguments.as_slice() {
        [only] => match only.to_str().and_then(archive::Command::parse) {
            Some(command) => archive::run(command),
            None => python_app::replace_process(&arguments),
        },
        _ => python_app::replace_process(&arguments),
    };
    let code = match result {
        Ok(code) => code,
        Err(message) => {
            eprintln!("pa: {message}");
            1
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}
