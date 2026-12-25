//! Starting kitty and placing its windows.

use super::plan::Plan;
use super::x11::Desktop;
use super::{agent_icon, note};
use crate::trace;
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const PLACEMENT_TIMEOUT: Duration = Duration::from_secs(10);
const PLACEMENT_INTERVAL: Duration = Duration::from_millis(100);
const FIRST_OFFSET: i32 = 48;
const OFFSET_STEP: i32 = 16;
const OFFSETS: i32 = 12;

/// Open every planned terminal.
///
/// Parameters: plans - terminals; place_on_primary - move them to the primary monitor.
/// Returns: how many terminals started.
pub fn open_all(plans: &[Plan], place_on_primary: bool) -> usize {
    trace!(
        "open_all: count={}, place_on_primary={place_on_primary}",
        plans.len()
    );
    let target = Some(place_on_primary)
        .filter(|place| *place)
        .and_then(|_| Desktop::connect())
        .and_then(|desktop| desktop.primary_corner().map(|corner| (desktop, corner)));
    let started = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_nanos();
    let token = format!("{}-{started}", std::process::id());
    let opened: Vec<String> = plans
        .iter()
        .enumerate()
        .filter_map(|(index, plan)| {
            let name = format!("phrase-automation-{token}-{index}");
            open(plan, target.is_some().then_some(name.as_str())).then_some(name)
        })
        .collect();
    if let Some((desktop, corner)) = target {
        place(&desktop, corner, &opened);
    }
    trace!("open_all: opened={}", opened.len());
    opened.len()
}

/// Start one detached kitty window.
///
/// The shell stays open after the command, so hotkeys typed into the window
/// keep working; `kitty --hold` would leave no live shell. Agent commands get
/// their own window class, which shows the provider's icon in the dock.
///
/// Parameters: plan - folder and command; name - window instance used to find it.
/// Returns: true when kitty started.
fn open(plan: &Plan, name: Option<&str>) -> bool {
    trace!("open: plan={plan:?}, name={name:?}");
    let mut command = Command::new("kitty");
    command.arg("--detach");
    let class = agent_icon::install_for(&plan.command);
    match (&class, name) {
        (Some(class), _) => command.args(["--class", class]),
        (None, Some(_)) => command.args(["--class", "kitty"]),
        (None, None) => &mut command,
    };
    if let Some(name) = name {
        command.args(["--name", name]);
    }
    command
        .arg("--directory")
        .arg(&plan.cwd)
        .args(["bash", "-c", &format!("{}; exec bash", plan.command)])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    // SAFETY: setsid is async-signal-safe and touches no memory of this process.
    unsafe {
        command.pre_exec(|| match libc::setsid() {
            -1 => Err(std::io::Error::last_os_error()),
            _ => Ok(()),
        });
    }
    let started = match command.spawn() {
        Ok(_) => true,
        Err(error) => {
            note!("could not start kitty in {}: {error}", plan.cwd.display());
            false
        }
    };
    trace!("open: started={started}");
    started
}

/// Wait for the windows and cascade them on the primary monitor.
///
/// Parameters: desktop - X11 connection; corner - monitor corner; names - instances.
/// Returns: nothing; windows that never appear are reported.
fn place(desktop: &Desktop, corner: (i32, i32), names: &[String]) {
    trace!("place: corner={corner:?}, names={names:?}");
    let mut pending: Vec<(&String, i32)> = names.iter().zip((0..OFFSETS).cycle()).collect();
    let deadline = Instant::now() + PLACEMENT_TIMEOUT;
    while !pending.is_empty() && Instant::now() < deadline {
        let windows = desktop.windows_by_instance();
        pending.retain(|(name, step)| {
            let offset = FIRST_OFFSET + step * OFFSET_STEP;
            !windows
                .get(*name)
                .is_some_and(|id| desktop.move_window(*id, corner.0 + offset, corner.1 + offset))
        });
        if !pending.is_empty() {
            std::thread::sleep(PLACEMENT_INTERVAL);
        }
    }
    if !pending.is_empty() {
        note!(
            "{} window(s) did not appear in time to be placed",
            pending.len()
        );
    }
    trace!("place: pending={}", pending.len());
}
