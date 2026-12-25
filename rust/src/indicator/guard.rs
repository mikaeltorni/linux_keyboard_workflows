//! Stops job indicators that a test run in any checkout starts on this desktop.

use crate::trace;
use std::os::fd::{AsRawFd, FromRawFd, OwnedFd};
use zbus::blocking::Connection;

const PROGRAM: &[u8] = b"kbw-job-indicator";
/// Older checkouts start the Python helper.
const PYTHON_ARGUMENTS: [&[u8]; 2] = [b"-m", b"src.notes.job_indicator_helper"];
const TEST_MARKER: &[u8] = b"PYTEST_CURRENT_TEST=";

/// Stop the owner of a new bus name when it is a test's indicator.
///
/// Parameters: connection - bus; name - unique name that just joined.
/// Returns: nothing; short-lived clients may already be gone.
pub fn check_client(connection: &Connection, name: &str) {
    trace!("check_client: name={name}");
    let process = connection
        .call_method(
            Some("org.freedesktop.DBus"),
            "/org/freedesktop/DBus",
            Some("org.freedesktop.DBus"),
            "GetConnectionUnixProcessID",
            &name,
        )
        .and_then(|reply| reply.body().deserialize::<u32>());
    if let Ok(process) = process {
        stop_test_indicator(process);
    }
    trace!("check_client: done");
}

/// Terminate a process only if it is a test's indicator.
///
/// Parameters: process - process ID.
/// Returns: nothing.
fn stop_test_indicator(process: u32) {
    trace!("stop_test_indicator: process={process}");
    // SAFETY: the call takes plain integers and returns a new descriptor or -1.
    let handle = unsafe { libc::syscall(libc::SYS_pidfd_open, process, 0) };
    if handle >= 0 {
        // SAFETY: the descriptor was just created and has no other owner.
        let handle = unsafe { OwnedFd::from_raw_fd(handle as i32) };
        // The held process is inspected afterwards, so a reused ID is never signaled.
        if is_test_indicator(process) {
            // SAFETY: a null signal information pointer is allowed.
            unsafe {
                libc::syscall(
                    libc::SYS_pidfd_send_signal,
                    handle.as_raw_fd(),
                    libc::SIGTERM,
                    std::ptr::null::<libc::siginfo_t>(),
                    0,
                )
            };
        }
    }
    trace!("stop_test_indicator: done");
}

/// Recognize an indicator started under pytest.
///
/// Parameters: process - process ID.
/// Returns: whether its command and environment both match.
fn is_test_indicator(process: u32) -> bool {
    trace!("is_test_indicator: process={process}");
    let read = |name: &str| std::fs::read(format!("/proc/{process}/{name}")).unwrap_or_default();
    let result = is_indicator(&read("cmdline"))
        && read("environ")
            .split(|byte| *byte == 0)
            .any(|entry| entry.starts_with(TEST_MARKER));
    trace!("is_test_indicator: result={result}");
    result
}

/// Recognize the command line of a native or Python indicator.
///
/// Parameters: command - NUL-terminated arguments.
/// Returns: whether it runs an indicator.
fn is_indicator(command: &[u8]) -> bool {
    trace!("is_indicator: length={}", command.len());
    let command = command.strip_suffix(&[0]).unwrap_or(command);
    let mut arguments = command.split(|byte| *byte == 0);
    let program = arguments.next().unwrap_or_default();
    let native = program.rsplit(|byte| *byte == b'/').next() == Some(PROGRAM);
    let result = native || arguments.eq(PYTHON_ARGUMENTS);
    trace!("is_indicator: result={result}");
    result
}

#[cfg(test)]
mod tests {
    use super::is_indicator;

    /// Match both kinds of indicator and nothing else.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn recognizes_indicators() {
        println!("parameters=none");
        for (command, expected) in [
            ("/x/dist/kbw-job-indicator\0", true),
            (
                "/usr/bin/python3\0-m\0src.notes.job_indicator_helper\0",
                true,
            ),
            ("/usr/bin/python3\0-m\0src.overlay.overlay_helper\0", false),
            (
                "/usr/bin/python3\0-m\0src.notes.job_indicator_helper\0-x\0",
                false,
            ),
            ("/bin/cat\0/x/dist/kbw-job-indicator\0", false),
            ("", false),
        ] {
            assert_eq!(is_indicator(command.as_bytes()), expected, "{command}");
        }
        println!("None");
    }
}
