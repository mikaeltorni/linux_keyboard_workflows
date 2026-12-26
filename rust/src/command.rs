//! Runs one program with a time limit.
pub mod variable;

use crate::trace;
use std::ffi::OsStr;
use std::fmt::Debug;
use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::time::{Duration, Instant};

/// Collect a stream on its own thread, so that a full pipe cannot stall the program.
///
/// Parameters: stream - one output of the program.
/// Returns: a channel that delivers the bytes at the end of the stream.
fn collect(mut stream: impl Read + Send + 'static) -> mpsc::Receiver<Vec<u8>> {
    trace!("command::collect: parameters=stream");
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        let mut bytes = Vec::new();
        let _ = stream.read_to_end(&mut bytes);
        let _ = sender.send(bytes);
    });
    trace!("command::collect: result=channel");
    receiver
}

/// Run a program in a folder.
///
/// Parameters: program - name on PATH; folder - working folder; arguments - operands;
/// limit - longest wait.
/// Returns: standard output, or what the program reported.
pub fn run<S: AsRef<OsStr> + Debug>(
    program: &str,
    folder: &Path,
    arguments: &[S],
    limit: Duration,
) -> Result<Vec<u8>, String> {
    trace!("command::run: program={program} folder={} arguments={arguments:?} limit={limit:?}", folder.display());
    let mut child = Command::new(program)
        .current_dir(folder)
        .args(arguments)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("{program}: {error}"))?;
    let deadline = Instant::now() + limit;
    let output = child.stdout.take().map(collect);
    let errors = child.stderr.take().map(collect);
    let receive = |channel: Option<mpsc::Receiver<Vec<u8>>>| {
        channel?.recv_timeout(deadline.saturating_duration_since(Instant::now())).ok()
    };
    let (Some(output), Some(errors)) = (receive(output), receive(errors)) else {
        let _ = child.kill();
        let _ = child.wait();
        return Err(format!("{program} {} timed out", arguments.first().map_or("".into(), |name| name.as_ref().to_string_lossy())));
    };
    let status = child.wait().map_err(|error| error.to_string())?;
    let result = if status.success() {
        Ok(output)
    } else {
        let detail = String::from_utf8_lossy(&errors).trim().to_owned();
        Err(if detail.is_empty() { format!("{program} ended with {status}") } else { detail })
    };
    trace!("command::run: result={:?}", result.as_ref().map(Vec::len));
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Report output, failures, a missing program and a program that hangs.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reports_each_outcome() {
        trace!("reports_each_outcome: parameters=none");
        let shell = |script: &str, limit| run("sh", Path::new("/"), &["-c", script], Duration::from_millis(limit));
        assert_eq!(shell("pwd", 5000).unwrap(), b"/\n");
        assert_eq!(shell("echo no >&2; exit 3", 5000).unwrap_err(), "no");
        assert!(shell("exit 3", 5000).unwrap_err().contains("ended with"));
        assert!(shell("exec sleep 20", 50).unwrap_err().contains("timed out"));
        assert!(run("no-such-program", Path::new("/"), &[""; 0], Duration::from_secs(1)).is_err());
        trace!("reports_each_outcome: result=()");
    }
}
