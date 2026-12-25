//! Commit of changed notes to the private repository.

use super::{git::Git, health, upload, Config};
use crate::notes::{lock, session, Outcome};
use crate::trace;
use std::path::Path;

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
        git.run(&["add", "--", "notes.json"])?;
        if !git.run(&["diff", "--cached", "--name-only"])?.trim().is_empty() {
            git.run(&["commit", "-m", message])?;
            health::ensure(git)?;
            upload(git)?;
        }
    }
    trace!("commit::commit: result=()");
    Ok(())
}
