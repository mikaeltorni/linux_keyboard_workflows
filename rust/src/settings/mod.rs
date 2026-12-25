//! The small settings commands: `pa env`, `pa ap` and `pa dupecheck_interval`.

mod autopush;
mod environment;
mod interval;

use crate::notes::{file, paths};
use crate::trace;
use std::path::{Path, PathBuf};

/// Locate the settings folder.
///
/// Parameters: none.
/// Returns: its path; it may not exist yet.
pub fn folder() -> PathBuf {
    trace!("settings::folder: parameters=none");
    let variable = |name: &str| std::env::var_os(name).filter(|value| !value.is_empty());
    let result = variable("KBW_CONFIG_DIR").map(PathBuf::from).unwrap_or_else(|| {
        variable("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|| paths::expand_user(Path::new("~/.config")))
            .join("phrase-automation")
    });
    trace!("settings::folder: result={}", result.display());
    result
}

/// A settings command with its options.
#[derive(Debug, PartialEq)]
pub enum Request {
    /// List documented environment variables.
    Environment { filter: Option<String>, json: bool },
    /// Show or switch automatic notes pushes.
    AutoPush { mode: Option<String> },
    /// Show or change how often the compose editor looks for duplicates.
    Interval { seconds: Option<f64> },
}

impl Request {
    /// Read the command line.
    ///
    /// Parameters: arguments - command name and its options.
    /// Returns: the request, or nothing for anything the Python parser must handle.
    pub fn parse(arguments: &[&str]) -> Option<Self> {
        trace!("settings::parse: arguments={arguments:?}");
        let result = match *arguments {
            ["env", ref options @ .., "--", filter] => environment_options(options).map(|request| {
                match request {
                    Self::Environment { json, .. } => {
                        Self::Environment { filter: Some(filter.to_owned()), json }
                    }
                    other => other,
                }
            }),
            ["env", ref options @ ..] => environment_options(options),
            ["ap"] => Some(Self::AutoPush { mode: None }),
            ["ap", "--", mode] => Some(Self::AutoPush { mode: Some(mode.to_owned()) }),
            ["ap", mode] if !mode.starts_with('-') => {
                Some(Self::AutoPush { mode: Some(mode.to_owned()) })
            }
            ["dupecheck_interval"] => Some(Self::Interval { seconds: None }),
            ["dupecheck_interval", seconds] => {
                seconds.trim().parse().ok().map(|value| Self::Interval { seconds: Some(value) })
            }
            _ => None,
        };
        trace!("settings::parse: result={result:?}");
        result
    }

    /// Run the command.
    ///
    /// Parameters: self - what to show or change.
    /// Returns: exit status, or why the setting could not be used.
    pub fn run(self) -> Result<u8, String> {
        trace!("settings::run: self={self:?}");
        let result = match self {
            Self::Environment { filter, json } => environment::print(filter.as_deref(), json),
            Self::AutoPush { mode } => autopush::run(mode.as_deref()),
            Self::Interval { seconds } => interval::run(seconds),
        };
        trace!("settings::run: result={result:?}");
        result
    }
}

/// Read the options of `pa env`.
///
/// Parameters: options - words after the command name.
/// Returns: the request, or nothing for unknown or repeated words.
fn environment_options(options: &[&str]) -> Option<Request> {
    trace!("settings::environment_options: options={options:?}");
    let (mut filter, mut json, mut known) = (None, false, true);
    for option in options {
        match *option {
            "--json" => json = true,
            word if !word.starts_with('-') && filter.is_none() => filter = Some(word.to_owned()),
            _ => known = false,
        }
    }
    let result = known.then_some(Request::Environment { filter, json });
    trace!("settings::environment_options: result={result:?}");
    result
}

/// Replace a settings file, keeping a symbolic link to it.
///
/// Parameters: path - settings file; contents - its new text.
/// Returns: unit once saved, or why the old file was kept.
fn save(path: &Path, contents: &str) -> Result<(), String> {
    trace!("settings::save: path={} contents={} bytes", path.display(), contents.len());
    file::replace_bytes(&paths::physical(path)?, ".settings.tmp", contents.as_bytes())?;
    trace!("settings::save: result=()");
    Ok(())
}
