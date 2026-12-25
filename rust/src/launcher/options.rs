//! Command line of the kitty launchers.

use crate::trace;
use std::ffi::OsString;

pub const USAGE: &str = "usage: kitty-{single,multi,split}-launcher --command COMMAND [options]

  --command COMMAND               shell command to run in the new terminals
  --cwd FOLDER                    folder to start in (default: the active window's shell)
  --skip-clean-git-command NAME   skip clean Git worktrees for this executable; repeatable
  --dry-run                       print the terminals as JSON without opening them";

/// Requested launch.
#[derive(Debug, Default)]
pub struct Options {
    pub command: String,
    pub cwd: Option<String>,
    pub skip_clean: Vec<String>,
    pub dry_run: bool,
}

/// Outcome of a valid command line.
pub enum Parsed {
    Help,
    Run(Options),
}

/// Parse the arguments after the program name.
///
/// Parameters: arguments - raw arguments, as `--name value` or `--name=value`.
/// Returns: the request, or an explanation of the invalid argument.
pub fn parse(arguments: impl Iterator<Item = OsString>) -> Result<Parsed, String> {
    trace!("parse: started");
    let mut arguments = arguments.map(|value| value.to_string_lossy().into_owned());
    let mut options = Options::default();
    let mut command = None;
    while let Some(argument) = arguments.next() {
        let (name, inline) = match argument.split_once('=') {
            Some((name, value)) => (name, Some(value.to_owned())),
            None => (argument.as_str(), None),
        };
        match (name, &inline) {
            ("-h" | "--help", None) => return Ok(Parsed::Help),
            ("--dry-run", None) => options.dry_run = true,
            ("--command" | "--cwd" | "--skip-clean-git-command", _) => {
                let value = inline
                    .or_else(|| arguments.next())
                    .ok_or_else(|| format!("{name} needs a value"))?;
                match name {
                    "--command" => command = Some(value),
                    "--cwd" => options.cwd = Some(value),
                    _ => options.skip_clean.push(value),
                }
            }
            _ => return Err(format!("unknown argument {argument}")),
        }
    }
    options.command = command.ok_or("--command is required")?;
    trace!("parse: options={options:?}");
    Ok(Parsed::Run(options))
}
