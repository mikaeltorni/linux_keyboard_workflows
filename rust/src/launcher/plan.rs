//! Which terminals to open, and with what command.

use super::{note, words};
use crate::trace;
use std::collections::HashSet;
use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::process::Command;

const GIT_CHECK_WORKERS: usize = 8;
const GIT_TIMEOUT_SECONDS: &str = "10";

/// How a command is spread over folders.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Mode {
    /// One terminal in the folder itself.
    Single,
    /// One terminal per repository inside the folder.
    Multi,
    /// Like Multi, running `cca` in the first half and `ca` in the rest.
    Split,
}

impl Mode {
    /// Match the name the launcher was started by.
    ///
    /// Parameters: program - name or path of the started file.
    /// Returns: the mode, or None for an unknown name.
    pub fn from_program(program: &OsStr) -> Option<Self> {
        let mode = match Path::new(program).file_name()?.to_str()? {
            "kitty-single-launcher" => Some(Self::Single),
            "kitty-multi-launcher" => Some(Self::Multi),
            "kitty-split-launcher" => Some(Self::Split),
            _ => None,
        };
        trace!("Mode::from_program: mode={mode:?}");
        mode
    }
}

/// One terminal to open.
#[derive(Debug, PartialEq)]
pub struct Plan {
    pub cwd: PathBuf,
    pub command: String,
}

/// Choose the terminals for a command.
///
/// Parameters: mode - spread; command - typed text; cwd - starting folder;
/// skip_clean - executables that need uncommitted changes.
/// Returns: the plans, empty when every folder was excluded or clean.
pub fn build(mode: Mode, command: &str, cwd: &Path, skip_clean: &[String]) -> Vec<Plan> {
    trace!(
        "build: mode={mode:?}, command={command:?}, cwd={}",
        cwd.display()
    );
    let repositories = match mode {
        Mode::Single => Vec::new(),
        Mode::Multi | Mode::Split => find_repositories(cwd),
    };
    // Split mode starts agents, so its clean worktrees are never skipped.
    let filter_clean = mode != Mode::Split
        && executable_name(command).is_some_and(|name| skip_clean.contains(&name));
    let (command, exclusions) = match mode {
        Mode::Single => (command.to_owned(), HashSet::new()),
        Mode::Multi | Mode::Split => separate_exclusions(command, &repositories),
    };
    let candidates: Vec<PathBuf> = if repositories.is_empty() {
        vec![cwd.to_path_buf()]
    } else {
        repositories
            .into_iter()
            .filter(|path| !exclusions.contains(&*folder_name(path)))
            .collect()
    };
    let folders = if filter_clean {
        keep_changed(candidates)
    } else {
        candidates
    };
    // A lone fallback terminal counts as the first half.
    let first_half = (folders.len() / 2).max(usize::from(folders.len() == 1 && folders[0] == cwd));
    let plans: Vec<Plan> = folders
        .into_iter()
        .enumerate()
        .map(|(index, cwd)| Plan {
            cwd,
            command: match mode {
                Mode::Split if index < first_half => with_prefix("cca", &command),
                Mode::Split => with_prefix("ca", &command),
                Mode::Single | Mode::Multi => command.clone(),
            },
        })
        .collect();
    trace!("build: plans={plans:?}");
    plans
}

/// Render plans for `--dry-run`.
///
/// Parameters: plans - terminals to show.
/// Returns: a JSON array of `cwd` and `command` objects.
pub fn to_json(plans: &[Plan]) -> String {
    trace!("to_json: count={}", plans.len());
    let entries: Vec<_> = plans
        .iter()
        .map(|plan| serde_json::json!({"cwd": plan.cwd.to_string_lossy(), "command": plan.command}))
        .collect();
    let text = serde_json::Value::from(entries).to_string();
    trace!("to_json: length={}", text.len());
    text
}

/// Put an agent command in front of the typed text.
///
/// Parameters: prefix - agent command; command - typed text, possibly empty.
/// Returns: the combined command.
fn with_prefix(prefix: &str, command: &str) -> String {
    let result = format!("{prefix} {}", command.trim()).trim_end().to_owned();
    trace!("with_prefix: prefix={prefix}, result={result:?}");
    result
}

/// Read the file name of a folder.
///
/// Parameters: path - folder path.
/// Returns: its last component as text.
fn folder_name(path: &Path) -> std::borrow::Cow<'_, str> {
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    trace!("folder_name: name={name}");
    name
}

/// Find the visible Git repositories directly inside a folder.
///
/// Parameters: parent - folder to scan; symlinks inside it are not followed.
/// Returns: paths sorted by name; empty when the folder cannot be read.
fn find_repositories(parent: &Path) -> Vec<PathBuf> {
    trace!("find_repositories: parent={}", parent.display());
    let mut found: Vec<PathBuf> = std::fs::read_dir(parent)
        .into_iter()
        .flatten()
        .flatten()
        .filter(|entry| entry.file_type().is_ok_and(|kind| kind.is_dir()))
        .map(|entry| entry.path())
        .filter(|path| !folder_name(path).starts_with('.') && is_repository(path))
        .collect();
    found.sort();
    trace!("find_repositories: found={found:?}");
    found
}

/// Test for a `.git` folder, or the `.git` file of a submodule or worktree.
///
/// Parameters: path - folder to test.
/// Returns: true for the root of a Git working tree.
fn is_repository(path: &Path) -> bool {
    let result = path.join(".git").exists();
    trace!("is_repository: path={}, result={result}", path.display());
    result
}

/// Split project exclusions from a command.
///
/// `command -- one two` excludes any names. `command --one` excludes only names
/// of existing projects, so ordinary flags stay in the command.
///
/// Parameters: command - typed text; repositories - known project folders.
/// Returns: the remaining command and the excluded names.
fn separate_exclusions(command: &str, repositories: &[PathBuf]) -> (String, HashSet<String>) {
    trace!("separate_exclusions: command={command:?}");
    let result = if let Some((text, excluded)) = command.split_once(" -- ") {
        let names = words::split(excluded)
            .unwrap_or_else(|| excluded.split_whitespace().map(String::from).collect());
        (text.trim_end().to_owned(), names.into_iter().collect())
    } else {
        let known: HashSet<_> = repositories.iter().map(|path| folder_name(path)).collect();
        let names: HashSet<String> = words::split(command)
            .unwrap_or_default()
            .iter()
            .filter_map(|word| word.strip_prefix("--"))
            .filter(|name| known.contains(*name))
            .map(String::from)
            .collect();
        if names.is_empty() {
            (command.to_owned(), names)
        } else {
            (remove_flags(command, &names), names)
        }
    };
    trace!("separate_exclusions: result={result:?}");
    result
}

/// Remove standalone `--name` flags without touching other spacing or quoting.
///
/// Parameters: command - typed text; names - flags to remove, without dashes.
/// Returns: the trimmed remaining text.
fn remove_flags(command: &str, names: &HashSet<String>) -> String {
    trace!("remove_flags: command={command:?}, names={names:?}");
    let kept: String = command
        .split_inclusive(char::is_whitespace)
        .map(|piece| {
            let word = piece.trim_end();
            match word.strip_prefix("--") {
                Some(name) if names.contains(name) => &piece[word.len()..],
                _ => piece,
            }
        })
        .collect();
    let result = kept.trim().to_owned();
    trace!("remove_flags: result={result:?}");
    result
}

/// Find the executable a shell command starts with.
///
/// Parameters: command - typed text; leading `env` and assignments are skipped.
/// Returns: its base name, or None for empty or unparsable text.
fn executable_name(command: &str) -> Option<String> {
    trace!("executable_name: command={command:?}");
    let words = words::split(command)?;
    let mut rest = words
        .iter()
        .skip_while(|word| is_assignment(word))
        .peekable();
    if rest.next_if(|word| *word == "env").is_some() {
        while rest
            .next_if(|word| word.starts_with('-') || is_assignment(word))
            .is_some()
        {}
    }
    let name = rest.next().map(|word| words::base_name(word).to_owned());
    trace!("executable_name: name={name:?}");
    name
}

/// Test for a `NAME=value` word.
///
/// Parameters: word - one shell word.
/// Returns: true when it assigns a variable.
fn is_assignment(word: &str) -> bool {
    let result = word.split_once('=').is_some_and(|(name, _)| {
        !name.is_empty()
            && !name.starts_with(|first: char| first.is_ascii_digit())
            && name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_')
    });
    trace!("is_assignment: word={word:?}, result={result}");
    result
}

/// Drop clean repositories, checking several at once.
///
/// Parameters: folders - candidate folders; non-repositories are kept.
/// Returns: the remaining folders in their original order.
fn keep_changed(folders: Vec<PathBuf>) -> Vec<PathBuf> {
    trace!("keep_changed: count={}", folders.len());
    let total = folders.len();
    let mut kept = Vec::new();
    for group in folders.chunks(GIT_CHECK_WORKERS) {
        std::thread::scope(|scope| {
            let checks: Vec<_> = group
                .iter()
                .map(|path| (path, scope.spawn(|| is_repository(path) && is_clean(path))))
                .collect();
            for (path, check) in checks {
                // A failed check keeps the terminal.
                if !check.join().unwrap_or(false) {
                    kept.push(path.clone());
                }
            }
        });
    }
    note!("skipped {} clean Git worktree(s)", total - kept.len());
    trace!("keep_changed: kept={kept:?}");
    kept
}

/// Ask Git whether a repository has no staged, unstaged or untracked changes.
///
/// Parameters: path - repository root.
/// Returns: false when it has changes or Git fails or takes too long.
fn is_clean(path: &Path) -> bool {
    trace!("is_clean: path={}", path.display());
    let result = Command::new("timeout")
        .args([GIT_TIMEOUT_SECONDS, "git", "-C"])
        .arg(path)
        .args(["status", "--porcelain=v1", "--untracked-files=normal"])
        .output();
    let clean = match result {
        Ok(output) if output.status.success() => output.stdout.trim_ascii().is_empty(),
        Ok(output) => {
            note!("git {} for {}; keeping it", output.status, path.display());
            false
        }
        Err(error) => {
            note!("could not run git for {}: {error}", path.display());
            false
        }
    };
    trace!("is_clean: clean={clean}");
    clean
}
