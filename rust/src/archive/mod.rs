//! 7z archives of the current directory, written beside it.
//!
//! The hotkeys can type only layout-safe letters, digits, spaces and hyphens, so
//! timestamps, collision handling and progress choices live here.

mod cache;
mod partial;
mod seven_zip;
mod target;

use crate::trace;
use std::path::{Path, PathBuf};

const WORKTREE_EXCLUSIONS: [&str; 2] = ["-x!.worktrees", "-xr!.worktrees"];

/// One archive subcommand.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Command {
    Full,
    WithoutWorktrees,
    Partial,
    Test,
}

impl Command {
    /// Match a subcommand name.
    ///
    /// Parameters: name - first command-line argument.
    /// Returns: the archive command, or None when the name is another command.
    pub fn parse(name: &str) -> Option<Self> {
        trace!("Command::parse: name={name}");
        let command = match name {
            "fast-archive" => Some(Self::Full),
            "fast-archive-noworktrees" => Some(Self::WithoutWorktrees),
            "fast-archive-partial" => Some(Self::Partial),
            "fast-archive-test" => Some(Self::Test),
            _ => None,
        };
        trace!("Command::parse: command={command:?}");
        command
    }
}

/// Run one archive command on the current directory.
///
/// Parameters: command - parsed subcommand.
/// Returns: the exit status, or a message describing the failure.
pub fn run(command: Command) -> Result<u8, String> {
    trace!("run: command={command:?}");
    let source = std::env::current_dir()
        .and_then(|path| path.canonicalize())
        .map_err(|error| format!("could not read the current directory: {error}"))?;
    let code = match command {
        Command::Full => create(&source, &[])?,
        Command::WithoutWorktrees => create(&source, &WORKTREE_EXCLUSIONS)?,
        Command::Partial => partial::run(&source)?,
        Command::Test => test(&source)?,
    };
    trace!("run: code={code}");
    Ok(code)
}

/// Require a parent directory that can hold the archive.
///
/// Parameters: source - resolved source directory.
/// Returns: its parent, or an error for the filesystem root.
fn parent_of(source: &Path) -> Result<&Path, String> {
    trace!("parent_of: source={}", source.display());
    let parent = source
        .parent()
        .ok_or("an archive needs a directory with a parent")?;
    trace!("parent_of: parent={}", parent.display());
    Ok(parent)
}

/// Archive the whole directory and remember the result for the test command.
///
/// Parameters: source - resolved source directory; exclusions - extra 7z switches.
/// Returns: zero, or an error when no complete archive exists.
fn create(source: &Path, exclusions: &[&str]) -> Result<u8, String> {
    trace!(
        "create: source={}, exclusions={exclusions:?}",
        source.display()
    );
    let executable = seven_zip::require()?;
    let archive = target::free_path(parent_of(source)?, source)?;
    let note = if exclusions.is_empty() {
        ""
    } else {
        " (excluding .worktrees)"
    };
    println!(
        "Archiving {} -> {}{note} [{} threads]",
        source.display(),
        archive.display(),
        seven_zip::threads()
    );
    seven_zip::create(&executable, source, &archive, exclusions)?;
    println!("Created {}", archive.display());
    cache::record(source, &archive);
    trace!("create: code=0");
    Ok(0)
}

/// Check the archive made last for this directory, or every one found beside it.
///
/// Parameters: source - resolved source directory.
/// Returns: zero when all archives are intact, one when none exist.
fn test(source: &Path) -> Result<u8, String> {
    trace!("test: source={}", source.display());
    let executable = seven_zip::require()?;
    let threads = seven_zip::threads();
    if let Some(cached) = cache::latest(source) {
        if cached.exists() {
            println!(
                "Testing cached latest archive: {} [{threads} threads]",
                cached.display()
            );
            seven_zip::test(&executable, &cached)?;
            trace!("test: code=0");
            return Ok(0);
        }
        println!(
            "Cached latest archive no longer exists: {}",
            cached.display()
        );
    }
    let parent = parent_of(source)?;
    let archives: Vec<PathBuf> = target::existing(parent, source)?;
    if archives.is_empty() {
        println!(
            "No archives found for '{}' in {}",
            target::folder_name(source).to_string_lossy(),
            parent.display()
        );
        trace!("test: code=1");
        return Ok(1);
    }
    for archive in &archives {
        println!("Testing {} [{threads} threads]", archive.display());
        seven_zip::test(&executable, archive)?;
    }
    trace!("test: code=0");
    Ok(0)
}
