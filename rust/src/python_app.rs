//! Hand-over to the Python application for commands not converted yet.

use crate::trace;
use std::ffi::OsString;
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::Command;

const PYTHON_COMMAND: &str = "pa-python";

/// Replace this process with the Python command.
///
/// Parameters: arguments - every argument after the program name.
/// Returns: only an error message, because success never returns.
pub fn replace_process(arguments: &[OsString]) -> Result<u8, String> {
    trace!("replace_process: argument_count={}", arguments.len());
    let program = locate();
    let error = Command::new(&program).args(arguments).exec();
    Err(format!(
        "could not start {}: {error}. Run install.sh again.",
        program.display()
    ))
}

/// Find the Python command, preferring the one installed beside this binary.
///
/// Parameters: none.
/// Returns: its absolute path, or the bare name for a PATH lookup.
fn locate() -> PathBuf {
    trace!("locate: parameters=none");
    let sibling = std::env::current_exe()
        .ok()
        .and_then(|path| Some(path.parent()?.join(PYTHON_COMMAND)))
        .filter(|path| path.is_file());
    let program = sibling.unwrap_or_else(|| PathBuf::from(PYTHON_COMMAND));
    trace!("locate: program={}", program.display());
    program
}
