//! Background jobs shown in the desktop taskbar as a StatusNotifierItem.
//!
//! The Python service sends `UPDATE`, `HIDE` and `QUIT` lines on stdin. When the
//! service restarts, a visible item stays until its successor has started.

mod bus;
mod guard;
mod item;
mod menu;
mod protocol;
mod state;

use crate::trace;
use bus::Taskbar;
use protocol::{Command, Reader};
use std::time::Duration;

/// Allow a failed startup, supervisor backoff and a second remote scan.
const RELOAD_TIME: Duration = Duration::from_secs(90);
const REFRESHING: &str = "⚙ Background jobs — Refreshing…";

/// Show jobs until the service quits or its replacement is ready.
///
/// Parameters: none, reads commands from stdin.
/// Returns: unit, or an error when the session bus is unavailable.
pub fn run() -> zbus::Result<()> {
    trace!("indicator::run: parameters=none");
    // tmux hangs up the entire foreground process group when the app reloads.
    // SAFETY: ignoring a signal installs no handler code.
    unsafe { libc::signal(libc::SIGHUP, libc::SIG_IGN) };
    if has_display() {
        let taskbar = Taskbar::connect()?;
        if follow(&taskbar)? {
            let successor = taskbar.successor()?;
            taskbar.show(REFRESHING)?;
            // A timeout means that no successor came, so the item leaves too.
            let _ = successor.recv_timeout(RELOAD_TIME);
        }
    }
    trace!("indicator::run: done");
    Ok(())
}

/// Apply commands until the service quits or closes the pipe.
///
/// Parameters: taskbar - published item.
/// Returns: whether the item was visible when the pipe closed.
fn follow(taskbar: &Taskbar) -> zbus::Result<bool> {
    trace!("indicator::follow: taskbar=item");
    let mut reader = Reader::new(std::io::stdin().lock());
    let mut announced = false;
    let mut visible = false;
    'pipe: while let Some(commands) = reader.next_batch() {
        for command in commands {
            match command {
                Command::Update(body) => {
                    taskbar.show(&body)?;
                    visible = true;
                }
                Command::Hide => {
                    taskbar.hide()?;
                    visible = false;
                }
                Command::Quit => {
                    visible = false;
                    break 'pipe;
                }
            }
            if !announced {
                taskbar.announce()?;
                announced = true;
            }
        }
    }
    trace!("indicator::follow: visible={visible}");
    Ok(visible)
}

/// Test whether this process belongs to a graphical session.
///
/// Parameters: none.
/// Returns: true when an X11 or Wayland display is named.
fn has_display() -> bool {
    trace!("has_display: parameters=none");
    let result = ["DISPLAY", "WAYLAND_DISPLAY"]
        .iter()
        .any(|name| std::env::var_os(name).is_some_and(|value| !value.is_empty()));
    trace!("has_display: result={result}");
    result
}
