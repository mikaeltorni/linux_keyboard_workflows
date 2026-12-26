//! Commit of changed notes to the private repository.

use super::{git::Git, health, upload, Config};
use crate::notes::{lock, session, Outcome};
use crate::trace;
use std::path::{Component, Path};

/// Save the application's notes to the repository, commit them, and push when enabled.
///
/// Parameters: config - repository settings; session - application's copy; message - commit text.
/// Returns: unit when finished or disabled, or why the change is not committed or pushed.
pub fn commit(config: &Config, session: &Path, message: &str) -> Outcome<()> {
    trace!("commit::commit: config={config:?} session={} message={message}", session.display());
    if config.auto_commit {
        let git = Git(&config.repo_dir);
        let metadata = config.repo_dir.join(".git");
        let saved = config.repo_dir.join("notes.json");
        {
            let _repository = lock::document(&metadata)?;
            health::ensure(git)?;
        }
        // The application takes these locks in either order, so none is kept while waiting.
        let held = lock::documents(&[&metadata, session, &saved])?;
        if session.exists() {
            session::copy(&held, session, &saved, session::Copy::Save)?;
        }
        notes(config, message)?;
    }
    trace!("commit::commit: result=()");
    Ok(())
}

/// Commit the saved notes while the caller holds the repository's lock.
///
/// Parameters: config - repository settings; message - commit text.
/// Returns: unit when finished or unchanged, or why they are not committed or pushed.
pub(super) fn notes(config: &Config, message: &str) -> Outcome<()> {
    trace!("commit::notes: config={config:?} message={message}");
    let git = Git(&config.repo_dir);
    git.run(&["add", "--", "notes.json"])?;
    record(config, &["diff", "--cached", "--name-only"], &["commit", "-m", message])?;
    trace!("commit::notes: result=()");
    Ok(())
}

/// Commit one file, and nothing else, while the caller holds the repository's lock.
///
/// Parameters: config - repository settings; path - file inside the repository;
/// message - commit text.
/// Returns: unit when finished or unchanged, or why it is not committed or pushed.
pub(super) fn file(config: &Config, path: &Path, message: &str) -> Outcome<()> {
    trace!("commit::file: config={config:?} path={} message={message}", path.display());
    let inside = path.components().all(|part| matches!(part, Component::Normal(_)));
    let name = path.to_str().filter(|name| inside && !name.is_empty());
    let name = name.ok_or("the file is outside the notes repository")?;
    let git = Git(&config.repo_dir);
    health::ensure(git)?;
    git.run(&["add", "--", name])?;
    record(
        config,
        &["diff", "--cached", "--name-only", "--", name],
        &["commit", "-m", message, "--", name],
    )?;
    trace!("commit::file: result=()");
    Ok(())
}

/// Commit staged changes, if there are any, and push when enabled.
///
/// Parameters: config - repository settings; staged - Git operands that list the changes;
/// commit - Git operands that commit them.
/// Returns: unit when finished or unchanged, or why they are not committed or pushed.
fn record(config: &Config, staged: &[&str], commit: &[&str]) -> Outcome<()> {
    trace!("commit::record: config={config:?} staged={staged:?} commit={commit:?}");
    let git = Git(&config.repo_dir);
    if !git.run(staged)?.trim().is_empty() {
        git.run(commit)?;
        health::ensure(git)?;
        upload(config)?;
    }
    trace!("commit::record: result=()");
    Ok(())
}
