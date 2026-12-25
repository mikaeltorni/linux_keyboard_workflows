//! Notes storage settings written by the installer.

use super::super::{paths, text::strip};
use crate::trace;
use std::collections::HashMap;
use std::path::{Path, PathBuf};

/// Settings of a private notes repository.
#[derive(Clone, Debug)]
pub struct Config {
    pub repo_dir: PathBuf,
    /// GitHub repository as OWNER/NAME.
    pub repo_slug: String,
    pub auto_commit: bool,
    pub auto_pull: bool,
    pub auto_push: bool,
}

impl Config {
    /// Read the settings again, so changes made by `pa ap` apply at once.
    ///
    /// Parameters: none.
    /// Returns: the repository settings, or nothing when notes are stored locally.
    pub fn load() -> Option<Self> {
        trace!("Config::load: parameters=none");
        let values = values(&path());
        let text = |key: &str| values.get(key).cloned().unwrap_or_default();
        let enabled = |key: &str| text(key).to_lowercase() == "true";
        let repo_dir = paths::expand_user(Path::new(&text("repo_dir")));
        let usable = text("mode") == "git"
            && !text("repo_dir").is_empty()
            && !text("repo_slug").is_empty()
            && repo_dir.join(".git").is_dir();
        let result = usable.then(|| Self {
            repo_dir,
            repo_slug: text("repo_slug"),
            auto_commit: enabled("auto_commit"),
            auto_pull: enabled("auto_pull"),
            auto_push: enabled("auto_commit") && enabled("auto_push"),
        });
        trace!("Config::load: result={result:?}");
        result
    }
}

/// Locate the settings file.
///
/// Parameters: none.
/// Returns: the configured path or the standard one.
pub fn path() -> PathBuf {
    trace!("config::path: parameters=none");
    let configured = std::env::var_os("KBW_NOTES_GIT_CONFIG").filter(|value| !value.is_empty());
    let result = configured.map(PathBuf::from).unwrap_or_else(|| {
        paths::expand_user(Path::new("~/.config/phrase-automation/notes-git.conf"))
    });
    trace!("config::path: result={}", result.display());
    result
}

/// Read `key=value` lines, skipping comments.
///
/// Parameters: path - settings file.
/// Returns: the values by key; nothing for an unreadable file.
pub fn values(path: &Path) -> HashMap<String, String> {
    trace!("config::values: path={}", path.display());
    let contents = std::fs::read(path).unwrap_or_default();
    let result: HashMap<String, String> = String::from_utf8_lossy(&contents)
        .lines()
        .filter(|line| !strip(line).starts_with('#'))
        .filter_map(|line| line.split_once('='))
        .map(|(key, value)| (strip(key).to_owned(), strip(value).to_owned()))
        .collect();
    trace!("config::values: count={}", result.len());
    result
}
