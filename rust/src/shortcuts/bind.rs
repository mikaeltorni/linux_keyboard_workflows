//! Adding a folder shortcut to the configuration file.

use super::command::expand_variables;
use super::load::{self, Source};
use super::sequence;
use crate::notes::{paths, storage};
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::HashSet;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

const SERVICE: &str = "phrase-automation-tmux.service";
/// The shortcut is invalid or taken; nothing changed.
const REJECTED: u8 = 1;
/// The configuration cannot be read or written.
const UNUSABLE: u8 = 2;

/// Why nothing was saved.
#[derive(Debug)]
pub struct Failure {
    pub code: u8,
    pub message: String,
}

/// Shortcut to add and what to do afterwards.
#[derive(Debug, Deserialize)]
pub struct Request {
    sequence: String,
    path: String,
    config: PathBuf,
    replace: bool,
    keep_service: bool,
    keep_uncommitted: bool,
}

/// Explain a failure.
///
/// Parameters: code - exit status; message - explanation.
/// Returns: the failure.
fn failure(code: u8, message: impl Into<String>) -> Failure {
    let message = message.into();
    trace!("bind::failure: code={code} message={message}");
    let result = Failure { code, message };
    trace!("bind::failure: result={result:?}");
    result
}

impl Request {
    /// Save the shortcut, commit the file and restart the service as requested.
    ///
    /// Parameters: self - the request.
    /// Returns: unit, or why the file is unchanged.
    pub fn run(&self) -> Result<(), Failure> {
        trace!("bind::Request::run: self={self:?}");
        if self.sequence.is_empty() {
            return Err(failure(REJECTED, "the sequence is empty"));
        }
        let folder = paths::expand_user(Path::new(&expand_variables(&self.path)));
        if self.path.is_empty() || !folder.is_dir() {
            return Err(failure(REJECTED, format!("{} is not a folder", folder.display())));
        }
        let project = storage::built_from();
        let source = Source { config: self.config.clone(), ..Source::installed(project) };
        let config = project.join(&self.config);
        let mut data = match config.exists() {
            // Never replace a damaged file, which still holds the user's shortcuts.
            true => load::read(&config).map_err(|error| failure(UNUSABLE, format!("{}: {error}", config.display())))?,
            false => source.fallback(),
        };
        let folder = folder.to_string_lossy().into_owned();
        let replaced = self.insert(&mut data, &source, &folder)?;
        let text = serde_json::to_string_pretty(&data).map_err(|error| failure(UNUSABLE, error.to_string()))? + "\n";
        std::fs::write(&config, text).map_err(|error| failure(UNUSABLE, format!("{}: {error}", config.display())))?;
        if !self.keep_uncommitted {
            let (action, suffix) = match replaced {
                0 => ("bind", String::new()),
                count => ("rebind", format!(" (replaced {count})")),
            };
            commit(&config, &format!("chore(bind-directory): {action} {} -> {folder}{suffix}", self.sequence));
        }
        if !self.keep_service {
            // The restart may stop this program's own caller, so do not wait for it.
            quiet(Command::new("systemctl").args(["--user", "--no-block", "restart", SERVICE]));
        }
        trace!("bind::Request::run: result=()");
        Ok(())
    }

    /// Put the shortcut in the configuration.
    ///
    /// Parameters: self - the request; data - configuration to change; source - where it came from; folder - folder to open.
    /// Returns: how many shortcuts it replaced, or why it is not allowed.
    fn insert(&self, data: &mut Value, source: &Source, folder: &str) -> Result<usize, Failure> {
        trace!("bind::Request::insert: self={self:?} folder={folder}");
        let loaded = source.load().map_err(|error| failure(UNUSABLE, error))?;
        let mut reserved: HashSet<String> = loaded.bindings.into_iter().map(|binding| binding.sequence).collect();
        if !data["bindings"].is_array() {
            data["bindings"] = json!([]);
        }
        let Some(bindings) = data["bindings"].as_array_mut() else {
            return Err(failure(UNUSABLE, "the bindings are not a list"));
        };
        let same = |entry: &Value| entry["sequence"] == self.sequence.as_str() || entry["path"] == folder;
        let replaced: Vec<Value> = bindings.iter().filter(|entry| same(entry)).cloned().collect();
        if !self.replace && (reserved.contains(&self.sequence) || !replaced.is_empty()) {
            return Err(failure(REJECTED, format!("'{}' or its folder already has a shortcut", self.sequence)));
        }
        for entry in &replaced {
            reserved.remove(entry["sequence"].as_str().unwrap_or_default());
        }
        let reserved: Vec<String> = reserved.into_iter().collect();
        if sequence::conflicts(&self.sequence, &reserved) {
            return Err(failure(REJECTED, format!("'{}' starts another shortcut or another starts it", self.sequence)));
        }
        bindings.retain(|entry| !same(entry));
        let name = Path::new(folder).file_name().map(|name| name.to_string_lossy().replace(['_', '-'], " ")).unwrap_or_default();
        let description = match name.trim() {
            "" => "Open bound directory".to_owned(),
            name => format!("Open {name} directory"),
        };
        bindings.push(json!({
            "sequence": self.sequence,
            "description": description,
            "action": "change_directory",
            "path": folder,
        }));
        trace!("bind::Request::insert: result={}", replaced.len());
        Ok(replaced.len())
    }
}

/// Commit the configuration file alone; the shortcut works without a commit.
///
/// Parameters: config - changed file; message - commit message.
/// Returns: unit.
fn commit(config: &Path, message: &str) {
    trace!("bind::commit: config={} message={message}", config.display());
    let folder = config.parent().unwrap_or(Path::new("/"));
    let git = |arguments: &[&str]| quiet(Command::new("git").current_dir(folder).args(arguments).arg("--").arg(config));
    let saved = git(&["add"]) && (git(&["diff", "--cached", "--quiet"]) || git(&["commit", "-m", message]));
    if !saved {
        eprintln!("The shortcut is saved, but {} could not be committed.", config.display());
    }
    trace!("bind::commit: result=() saved={saved}");
}

/// Run a program without showing its output.
///
/// Parameters: command - the program.
/// Returns: whether it succeeded.
fn quiet(command: &mut Command) -> bool {
    trace!("bind::quiet: command={command:?}");
    let status = command.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()).status();
    let result = status.is_ok_and(|status| status.success());
    trace!("bind::quiet: result={result}");
    result
}
