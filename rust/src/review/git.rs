//! Runs one Git command with a time limit.
use crate::command;
use crate::trace;
use std::path::Path;
use std::time::Duration;

/// Run Git in a checkout.
///
/// Parameters: root - checkout; arguments - Git operands; limit - longest wait.
/// Returns: standard output, or what Git reported.
pub fn run(root: &Path, arguments: &[&str], limit: Duration) -> Result<Vec<u8>, String> {
    trace!("git::run: root={} arguments={arguments:?} limit={limit:?}", root.display());
    let result = command::run("git", root, arguments, limit);
    trace!("git::run: result={:?}", result.as_ref().map(Vec::len));
    result
}

/// Split names that Git separated with NUL bytes.
///
/// Parameters: output - text of a `-z` command.
/// Returns: the names.
pub fn names(output: &[u8]) -> Vec<Vec<u8>> {
    trace!("git::names: bytes={}", output.len());
    let result: Vec<Vec<u8>> =
        output.split(|byte| *byte == 0).filter(|name| !name.is_empty()).map(<[u8]>::to_vec).collect();
    trace!("git::names: result={}", result.len());
    result
}
