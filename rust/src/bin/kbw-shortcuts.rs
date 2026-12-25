//! Shortcuts for the Python service: questions as JSON on standard input, or
//! `bind --sequence KEYS --path FOLDER --config FILE [--replace] [--no-restart] [--no-auto-commit]`.

use keyboard_workflows::shortcuts::{bind, listing, load::Source, sequence, Binding};
use keyboard_workflows::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::process::ExitCode;

/// One question, read as JSON from standard input.
#[derive(Debug, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case")]
enum Request {
    /// Read the configuration.
    Load(Source),
    /// Lay out a list of shortcuts.
    List { bindings: Vec<Binding> },
    /// Choose keys for a folder name.
    Suggest { name: String, reserved: Vec<String> },
    /// Check keys against those in use.
    Conflicts { sequence: String, reserved: Vec<String> },
}

/// Save a shortcut or answer one question on standard output.
///
/// Parameters: none; reads the arguments and standard input.
/// Returns: 0 on success, otherwise 1 or 2 with a message on standard error.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let arguments: Vec<String> = std::env::args_os().skip(1).map(|word| word.to_string_lossy().into_owned()).collect();
    let result = match arguments.split_first() {
        Some((name, options)) if name == "bind" => bind::Request::parse(options).and_then(|request| request.run()),
        Some((name, _)) => Err(bind::Failure { code: 2, message: format!("unknown command {name}") }),
        None => answer().map(|reply| println!("{reply}")).map_err(|message| bind::Failure { code: 1, message }),
    };
    let code = match result {
        Ok(()) => 0,
        Err(failure) => {
            eprintln!("{}", failure.message);
            failure.code
        }
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}

/// Read and answer the question.
///
/// Parameters: none.
/// Returns: the JSON answer, or what is invalid.
fn answer() -> Result<Value, String> {
    trace!("answer: parameters=none");
    let request: Request = serde_json::from_reader(std::io::stdin().lock()).map_err(|error| format!("invalid request: {error}"))?;
    let result = match request {
        Request::Load(source) => json!(source.load()?),
        Request::List { bindings } => json!(listing::format(&bindings)),
        Request::Suggest { name, reserved } => json!(sequence::suggest(&name, &reserved)),
        Request::Conflicts { sequence, reserved } => json!(sequence::conflicts(&sequence, &reserved)),
    };
    trace!("answer: result=<json>");
    Ok(result)
}
