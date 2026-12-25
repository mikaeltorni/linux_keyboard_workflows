//! Kitty terminals opened from a typed command.

mod agent_icon;
mod directory;
mod options;
mod plan;
mod terminal;
mod words;
mod x11;

use crate::trace;
use options::{Options, Parsed};
use plan::Mode;
use std::ffi::{OsStr, OsString};

/// Write one launcher message; the service appends stderr to `.log/command_overlay.log`.
macro_rules! note {
    ($($argument:tt)*) => { eprintln!("kitty-launcher: {}", format!($($argument)*)) };
}
use note;

/// Open the terminals requested on the command line.
///
/// Parameters: program - name it was started by; arguments - remaining arguments.
/// Returns: 0 on success, 1 when no terminal opened, 2 for invalid arguments.
pub fn run(program: &OsStr, arguments: impl Iterator<Item = OsString>) -> u8 {
    trace!("run: program={}", program.display());
    let Some(mode) = Mode::from_program(program) else {
        note!("start it as kitty-single-launcher, kitty-multi-launcher or kitty-split-launcher");
        return 2;
    };
    let code = match options::parse(arguments) {
        Ok(Parsed::Help) => {
            println!("{}", options::USAGE);
            0
        }
        Ok(Parsed::Run(options)) => launch(mode, &options),
        Err(message) => {
            note!("{message}\n{}", options::USAGE);
            2
        }
    };
    trace!("run: code={code}");
    code
}

/// Build the launch plans and open or print them.
///
/// Parameters: mode - selection of folders; options - parsed command line.
/// Returns: 0 on success, or 1 when every terminal failed to open.
fn launch(mode: Mode, options: &Options) -> u8 {
    trace!("launch: mode={mode:?}, options={options:?}");
    let cwd = directory::resolve(options.cwd.as_deref());
    let plans = plan::build(mode, &options.command, &cwd, &options.skip_clean);
    note!(
        "{} terminal(s) for {:?} in {}",
        plans.len(),
        options.command,
        cwd.display()
    );
    let code = if options.dry_run {
        println!("{}", plan::to_json(&plans));
        0
    } else if plans.is_empty() {
        0
    } else {
        // A single terminal keeps the position the window manager chooses.
        let opened = terminal::open_all(&plans, mode != Mode::Single);
        note!("opened {opened}/{} terminal(s)", plans.len());
        u8::from(opened == 0)
    };
    trace!("launch: code={code}");
    code
}
