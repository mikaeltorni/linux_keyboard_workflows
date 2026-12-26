//! Answers the application's questions about its notes repository.
//!
//! The application already holds the repository's lock, so nothing here waits for it.

use super::{commit, git::Git, health, pull_held, Config};
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::PathBuf;

/// Everything an operation may need; each one reads only its own fields.
#[derive(Deserialize, Default)]
#[serde(default)]
struct Question {
    config: Option<Config>,
    path: PathBuf,
    message: String,
}

/// Run one `sync_` operation.
///
/// Parameters: name - operation; arguments - its JSON values.
/// Returns: the result, or why the request is invalid or failed.
pub fn answer(name: &str, arguments: Value) -> Result<Value, String> {
    trace!("sync::answer: name={name}");
    let asked: Question =
        serde_json::from_value(arguments).map_err(|error| format!("invalid request: {error}"))?;
    let config = || asked.config.as_ref().ok_or("invalid request: config is missing");
    let result = match name {
        "sync_settings" => json!(Config::read(&asked.path)),
        "sync_distance" => json!(distance(Git(&asked.path))),
        "sync_changed" => json!(changed(Git(&asked.path))),
        "sync_check" => json!(health::ensure(Git(&config()?.repo_dir))?),
        "sync_pull" => json!(pull_held(config()?)?),
        "sync_commit" => json!(commit::notes(config()?, &asked.message)?),
        "sync_commit_file" => json!(commit::file(config()?, &asked.path, &asked.message)?),
        other => return Err(format!("unknown operation {other}")),
    };
    trace!("sync::answer: result={result}");
    Ok(result)
}

/// Tell whether the notes differ from the last commit.
///
/// Parameters: git - the repository.
/// Returns: true for staged, unstaged or new notes; false when Git cannot tell.
fn changed(git: Git) -> bool {
    trace!("sync::changed: git={git:?}");
    let result = git.value(&["status", "--porcelain", "--", "notes.json"]).is_some();
    trace!("sync::changed: result={result}");
    result
}

/// Count the commits that only the remote or only the local branch has, without fetching.
///
/// Parameters: git - the repository.
/// Returns: commits behind and ahead, or nothing without a branch and its remote copy.
fn distance(git: Git) -> Option<(u64, u64)> {
    trace!("sync::distance: git={git:?}");
    let result = git.value(&["symbolic-ref", "--short", "HEAD"]).and_then(|branch| {
        let range = format!("refs/remotes/origin/{branch}...HEAD");
        let counts = git.value(&["rev-list", "--left-right", "--count", &range])?;
        let (behind, ahead) = counts.split_once('\t')?;
        Some((behind.parse().ok()?, ahead.parse().ok()?))
    });
    trace!("sync::distance: result={result:?}");
    result
}
