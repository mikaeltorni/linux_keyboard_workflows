//! Clones one repository and reports the progress of Git.
use super::local::Item;
use crate::jobs::Progress;
use crate::trace;
use regex::Regex;
use serde::Serialize;
use std::io::Read;
use std::os::unix::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::{mpsc, LazyLock};
use std::time::{Duration, Instant};

/// Longest time for one clone.
const LIMIT: Duration = Duration::from_secs(600);
/// Most characters of an error to show.
const SHOWN: usize = 200;

/// A progress line of Git, such as `Receiving objects:  45% (9/20), 1.20 MiB | 1 MiB/s`.
static LINE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"(?i)^(?:remote:\s*)?(Counting objects|Compressing objects|Receiving objects|Resolving deltas",
        r"|Filtering content|Updating files|Checking out files):\s*(\d+)%(?:\s*\(([^)]*)\))?(.*)$",
    ))
    .expect("fixed pattern")
});

/// Progress of a clone.
#[derive(Serialize, Debug, PartialEq)]
pub struct Sample {
    percent: u32,
    stage: String,
    detail: String,
    raw_line: String,
}

/// Outcome of one clone.
#[derive(Serialize, Debug, PartialEq)]
pub struct Outcome {
    ok: bool,
    message: String,
}

/// Read one progress line of Git.
///
/// Parameters: line - text without line ends.
/// Returns: the progress, or nothing for other output.
fn parse(line: &str) -> Option<Sample> {
    trace!("run::parse: line={line}");
    let line = line.trim();
    let parts = LINE.captures(line)?;
    let count = parts.get(3).map_or("", |part| part.as_str().trim());
    let rest = parts[4].trim_matches([' ', ',']);
    let rest = if matches!(rest.to_lowercase().as_str(), "done" | "done.") { "" } else { rest };
    let detail: Vec<&str> = [count, rest].into_iter().filter(|part| !part.is_empty()).collect();
    let result = Sample {
        percent: parts[2].parse::<u32>().unwrap_or(100).min(100),
        stage: parts[1].trim().into(),
        detail: detail.join(", "),
        raw_line: line.into(),
    };
    trace!("run::parse: result={result:?}");
    Some(result)
}

/// Stop a clone together with the Git processes it started.
///
/// Parameters: child - leader of its own process group.
/// Returns: nothing.
fn stop(child: &mut Child) {
    trace!("run::stop: child={}", child.id());
    // SAFETY: the group belongs to our child, which is not reaped yet, so its number is not reused.
    unsafe { libc::kill(-(child.id() as i32), libc::SIGTERM) };
    let _ = child.wait();
    trace!("run::stop: result=()");
}

/// Run a clone and pass on each progress line.
///
/// Parameters: command - prepared command; limit - longest time; report - receives progress.
/// Returns: unit, or what went wrong.
fn follow(command: &mut Command, limit: Duration, report: impl Fn(Sample)) -> Result<(), String> {
    trace!("run::follow: command={command:?} limit={limit:?}");
    let mut child = command
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped())
        .process_group(0)
        .spawn()
        .map_err(|error| error.to_string())?;
    let mut stream = child.stderr.take().ok_or("no error output")?;
    let (sender, receiver) = mpsc::channel();
    std::thread::spawn(move || {
        let mut part = [0; 4096];
        while let Ok(count @ 1..) = stream.read(&mut part) {
            if sender.send(part[..count].to_vec()).is_err() {
                break;
            }
        }
    });
    let deadline = Instant::now() + limit;
    let (mut pending, mut messages) = (Vec::new(), Vec::new());
    let mut take = |line: &[u8]| {
        let line = String::from_utf8_lossy(line).trim().to_owned();
        match parse(&line) {
            Some(sample) => report(sample),
            None if line.is_empty() => {}
            None => messages.push(line),
        }
    };
    loop {
        match receiver.recv_timeout(deadline.saturating_duration_since(Instant::now())) {
            Ok(bytes) => {
                pending.extend(bytes);
                // Git rewrites a progress line with a carriage return.
                while let Some(end) = pending.iter().position(|byte| matches!(byte, b'\r' | b'\n')) {
                    take(&pending[..end]);
                    pending.drain(..=end);
                }
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => break,
            Err(mpsc::RecvTimeoutError::Timeout) => {
                stop(&mut child);
                return Err("clone timed out".into());
            }
        }
    }
    take(&pending);
    let status = child.wait().map_err(|error| error.to_string())?;
    if !status.success() {
        let text = messages.join("\n");
        let start = text.char_indices().rev().nth(SHOWN - 1).map_or(0, |(index, _)| index);
        return Err(if text.is_empty() { "clone failed".into() } else { text[start..].to_owned() });
    }
    trace!("run::follow: result=()");
    Ok(())
}

/// Clone the main branch of a repository.
///
/// Parameters: item - planned clone; progress - receives each progress line.
/// Returns: whether the repository is present now, with a short message.
pub fn clone(item: &Item, progress: &Progress) -> Outcome {
    trace!("run::clone: item={item:?}");
    let target = Path::new(&item.target_path);
    let branch = if item.default_branch.is_empty() { "main" } else { &item.default_branch };
    let work = || {
        if item.action == "skip" || target.symlink_metadata().is_ok() {
            return Ok(if item.reason.is_empty() { "already present".into() } else { item.reason.clone() });
        }
        let parent = target.parent().unwrap_or(Path::new("/"));
        std::fs::create_dir_all(parent).map_err(|error| format!("cannot create {}: {error}", parent.display()))?;
        let mut command = Command::new("gh");
        command
            .args(["repo", "clone", &item.full_name, &item.target_path, "--"])
            .args(["--progress", "--branch", branch, "--single-branch"])
            .current_dir(parent);
        follow(&mut command, LIMIT, |sample| progress.send(sample))?;
        let line = format!("Done: {branch}");
        progress.send(Sample { percent: 100, stage: "Done".into(), detail: branch.into(), raw_line: line });
        Ok(format!("cloned {branch}"))
    };
    let result = match work() {
        Ok(message) => Outcome { ok: true, message },
        Err(message) => Outcome { ok: false, message },
    };
    trace!("run::clone: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;

    /// Read each part of a progress line.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reads_progress_lines() {
        trace!("reads_progress_lines: parameters=none");
        let sample = parse("Receiving objects:  45% (1234/2500), 1.20 MiB | 500.00 KiB/s").unwrap();
        assert_eq!((sample.percent, sample.stage.as_str()), (45, "Receiving objects"));
        assert_eq!(sample.detail, "1234/2500, 1.20 MiB | 500.00 KiB/s");
        assert_eq!(parse("remote: Counting objects: 100% (5/5), done.").unwrap().detail, "5/5");
        assert_eq!(parse("Cloning into 'x'..."), None);
        trace!("reads_progress_lines: result=()");
    }

    /// Report progress, keep the end of an error, and stop a clone that hangs.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn follows_a_command() {
        trace!("follows_a_command: parameters=none");
        let seen = RefCell::new(Vec::new());
        let run = |script: &str, limit| {
            follow(Command::new("sh").args(["-c", script]), Duration::from_millis(limit), |sample| {
                seen.borrow_mut().push(sample.percent)
            })
        };
        assert_eq!(run(r"printf 'Receiving objects: 10%% (1/9)\rReceiving objects: 90%% (8/9)\nResolving deltas: 100%% (1/1)' >&2", 5000), Ok(()));
        assert_eq!(*seen.borrow(), [10, 90, 100]);
        assert_eq!(run("echo 'fatal: no' >&2; exit 1", 5000), Err("fatal: no".into()));
        assert_eq!(run("exit 1", 5000), Err("clone failed".into()));
        let start = Instant::now();
        assert_eq!(run("sleep 20 & sleep 20", 100), Err("clone timed out".into()));
        assert!(start.elapsed() < Duration::from_secs(5));
        trace!("follows_a_command: result=()");
    }
}
