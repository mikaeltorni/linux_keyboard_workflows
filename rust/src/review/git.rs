//! Runs one Git command with a time limit.
use crate::trace;
use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::time::{Duration, Instant};

/// Collect a stream on its own thread, so that a full pipe cannot stall Git.
///
/// Parameters: stream - one output of the command.
/// Returns: a channel that delivers the bytes at the end of the stream.
fn collect(mut stream: impl Read + Send + 'static) -> mpsc::Receiver<Vec<u8>> {
    trace!("git::collect: parameters=stream");
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = stream.read_to_end(&mut bytes);
        let _ = sender.send(bytes);
    });
    trace!("git::collect: result=channel");
    receiver
}

/// Run Git in a checkout.
///
/// Parameters: root - checkout; arguments - Git operands; limit - longest wait.
/// Returns: standard output, or what Git reported.
pub fn run(root: &Path, arguments: &[&str], limit: Duration) -> Result<Vec<u8>, String> {
    trace!("git::run: root={} arguments={arguments:?} limit={limit:?}", root.display());
    let mut child = Command::new("git")
        .arg("-C")
        .arg(root)
        .args(arguments)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("git: {error}"))?;
    let deadline = Instant::now() + limit;
    let output = child.stdout.take().map(collect);
    let errors = child.stderr.take().map(collect);
    let receive = |channel: Option<mpsc::Receiver<Vec<u8>>>| {
        channel?.recv_timeout(deadline.saturating_duration_since(Instant::now())).ok()
    };
    let (Some(output), Some(errors)) = (receive(output), receive(errors)) else {
        let _ = child.kill();
        let _ = child.wait();
        return Err(format!("git {} timed out", arguments.first().unwrap_or(&"")));
    };
    let status = child.wait().map_err(|error| error.to_string())?;
    let result = if status.success() {
        Ok(output)
    } else {
        let detail = String::from_utf8_lossy(&errors).trim().to_owned();
        Err(if detail.is_empty() { format!("git ended with {status}") } else { detail })
    };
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
