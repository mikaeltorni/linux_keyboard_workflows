//! Bounded clipboard subprocesses. Writers discard their output because
//! selection owners can outlive the original command and inherit its pipes.
use crate::trace;
use std::io::{self, Read, Write};
use std::os::fd::AsRawFd;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

const LIMIT: Duration = Duration::from_millis(1500);

/// Transfer bytes without waiting forever for a pipe inherited by a child.
/// Parameters: stream - owned pipe; transfer - read or write one chunk; deadline - last permitted instant.
/// Returns: success after EOF or complete input, or an I/O failure.
fn pump<S: AsRawFd>(
    mut stream: S,
    mut transfer: impl FnMut(&mut S) -> io::Result<bool>,
    deadline: Instant,
) -> io::Result<()> {
    trace!("pump: stream=<pipe> transfer=<callback> deadline={deadline:?}");
    let fd = stream.as_raw_fd();
    // SAFETY: this stream owns its valid descriptor until the loop finishes.
    if unsafe { libc::fcntl(fd, libc::F_SETFL, libc::O_NONBLOCK) } < 0 {
        return Err(io::Error::last_os_error());
    }
    loop {
        if Instant::now() >= deadline {
            return Err(io::ErrorKind::TimedOut.into());
        }
        match transfer(&mut stream) {
            Ok(true) => break,
            Ok(false) => (),
            Err(e) if e.kind() == io::ErrorKind::WouldBlock => {
                std::thread::sleep(Duration::from_millis(2))
            }
            Err(e) if e.kind() == io::ErrorKind::Interrupted => (),
            Err(e) => return Err(e),
        }
    }
    trace!("pump: result=()");
    Ok(())
}

/// Exchange UTF-8 data with the tool, allowing an empty successful selection.
/// Parameters: child - started utility; text - input for a write; deadline - shared time limit.
/// Returns: trimmed output or an error.
fn exchange(child: &mut Child, text: Option<&str>, deadline: Instant) -> io::Result<String> {
    trace!(
        "exchange: child={} text=<redacted> deadline={deadline:?}",
        child.id()
    );
    let mut data = Vec::new();
    if let Some(text) = text {
        let mut bytes = text.as_bytes();
        pump(
            child.stdin.take().expect("piped input"),
            |pipe| {
                if !bytes.is_empty() {
                    let written = pipe.write(bytes)?;
                    bytes = &bytes[written..];
                }
                Ok(bytes.is_empty())
            },
            deadline,
        )?;
    } else {
        let mut buffer = [0; 16384];
        pump(
            child.stdout.take().expect("piped output"),
            |pipe| {
                let size = pipe.read(&mut buffer)?;
                data.extend_from_slice(&buffer[..size]);
                Ok(size == 0)
            },
            deadline,
        )?;
    }
    while child.try_wait()?.is_none() {
        if Instant::now() >= deadline {
            return Err(io::ErrorKind::TimedOut.into());
        }
        std::thread::sleep(Duration::from_millis(2));
    }
    let result = String::from_utf8(data)
        .map_err(|_| io::ErrorKind::InvalidData)?
        .replace("\r\n", "\n")
        .replace('\r', "\n")
        .trim()
        .to_owned();
    trace!("exchange: result=<redacted>");
    Ok(result)
}

/// Execute a clipboard command and reap it even on timeout.
/// Parameters: argv - executable and operands; text - input, absent for a read.
/// Returns: selected text or an empty write receipt on success, otherwise None.
pub fn execute(argv: &[String], text: Option<&str>) -> Option<String> {
    trace!("execute: argv=<redacted> text=<redacted>");
    let result = argv.split_first().and_then(|(program, args)| {
        let mut child = Command::new(program)
            .args(args)
            .stdin(if text.is_some() {
                Stdio::piped()
            } else {
                Stdio::null()
            })
            .stdout(if text.is_some() {
                Stdio::null()
            } else {
                Stdio::piped()
            })
            .stderr(Stdio::null())
            .spawn()
            .ok()?;
        let output = exchange(&mut child, text, Instant::now() + LIMIT);
        if output.is_err() {
            let _ = child.kill();
        }
        child.wait().ok()?.success().then(|| output.ok()).flatten()
    });
    trace!("execute: result=<redacted> success={}", result.is_some());
    result
}
