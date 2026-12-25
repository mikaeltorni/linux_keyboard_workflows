//! `pa`: runs converted commands natively and hands every other one to Python.

use keyboard_workflows::{archive, done, edit, python_app, report::Request, settings, shortcuts, trace, transfer};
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
    let words: Vec<&str> = arguments.iter().map_while(|argument| argument.to_str()).collect();
    let archive = match words[..] {
        [name] if arguments.len() == 1 => archive::Command::parse(name),
        _ => None,
    };
    let complete = words.len() == arguments.len();
    let report = Request::parse(&words).filter(|_| complete);
    let setting = settings::Request::parse(&words).filter(|_| complete);
    let transfer = transfer::Request::parse(&words).filter(|_| complete);
    let done = done::Request::parse(&words).filter(|_| complete);
    let shortcut = shortcuts::command::Request::parse(&words).filter(|_| complete);
    let edit = edit::Request::parse(&words).filter(|_| complete);
    let launch = edit::launch::Launch::parse(&words).filter(|_| complete);
    let result = if let Some(command) = archive {
        archive::run(command)
    } else if let Some(request) = report {
        request.run()
    } else if let Some(request) = setting {
        request.run()
    } else if let Some(request) = edit {
        request.run()
    } else if let Some(launch) = launch {
        launch.run()
    } else if let Some(request) = transfer {
        request.run()
    } else if let Some(request) = shortcut {
        request.run()
    } else if let Some(request) = done {
        request.run()
    } else {
        python_app::replace_process(&arguments)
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
