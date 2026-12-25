//! Settings written during installation.

mod color_editor;
mod deadline;
mod notes_storage;
mod openrouter_key;

use crate::trace;
use std::path::Path;

const USAGE: &str = "usage: kbw-setup deadline-notifications --config FILE [--rgb R,G,B] \
[--corner CORNER] [--non-interactive] [--status]
       kbw-setup copy-openrouter-key SOURCE_ENV TARGET_ENV
       kbw-setup notes-storage --mode local|git --repo-dir DIR --fallback FILE --config FILE \
[--repo NAME] [--source-json FILE]";

/// Why a command stopped, which selects its exit status.
#[derive(Debug)]
pub enum Failure {
    Usage(String),
    Operation(String),
    Cancelled,
}

/// Run one settings command and report its failure on stderr.
///
/// Parameters: arguments - command name followed by its options.
/// Returns: 0 on success, 1 on failure, 2 for invalid arguments, 130 when cancelled.
pub fn run(arguments: &[String]) -> u8 {
    trace!("setup::run: arguments={arguments:?}");
    let result = match arguments {
        [command, options @ ..] if command == "deadline-notifications" => deadline::run(options),
        [command, options @ ..] if command == "notes-storage" => notes_storage::run(options),
        [command, source, target] if command == "copy-openrouter-key" => {
            openrouter_key::copy(Path::new(source), Path::new(target)).map_err(Failure::Operation)
        }
        [help] if help == "--help" || help == "-h" => {
            println!("{USAGE}");
            Ok(())
        }
        _ => Err(Failure::Usage("unknown command or operands".into())),
    };
    let code = match result {
        Ok(()) => 0,
        Err(Failure::Operation(message)) => {
            eprintln!("kbw-setup: {message}");
            1
        }
        Err(Failure::Usage(message)) => {
            eprintln!("kbw-setup: {message}\n{USAGE}");
            2
        }
        Err(Failure::Cancelled) => 130,
    };
    trace!("setup::run: code={code}");
    code
}
