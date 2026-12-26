//! Exchange of notes with the private repository and its remote.

pub mod api;
mod commit;
pub mod config;
mod conflicts;
mod git;
mod health;

pub use commit::commit;
pub use config::Config;

use super::{lock, Outcome};
use crate::trace;
use conflicts::Sides;
use git::Git;

/// Fetch and merge remote notes when automatic pulls are enabled.
///
/// Both sides' notes are kept. When the same note changed on both, the committed local one wins.
///
/// Parameters: config - repository settings.
/// Returns: unit when finished or disabled, or why the local notes were left as they were.
pub fn pull(config: &Config) -> Outcome<()> {
    trace!("sync::pull: config={config:?}");
    if config.auto_pull {
        let _held = lock::document(&config.repo_dir.join(".git"))?;
        pull_held(config)?;
    }
    trace!("sync::pull: result=()");
    Ok(())
}

/// Fetch and merge remote notes while the caller holds the repository's lock.
///
/// Parameters: config - repository settings.
/// Returns: unit when finished, or why the local notes were left as they were.
fn pull_held(config: &Config) -> Outcome<()> {
    trace!("sync::pull_held: config={config:?}");
    let git = Git(&config.repo_dir);
    health::ensure(git)?;
    let stashed = stash(git)?;
    let merged = fetch_and_merge(git);
    // Uncommitted work returns even when the remote could not be merged.
    if stashed {
        restore(git)?;
    }
    if merged? {
        upload(config)?;
    }
    trace!("sync::pull_held: result=()");
    Ok(())
}

/// Put uncommitted changes aside.
///
/// Parameters: git - the repository.
/// Returns: whether there were any, or why they could not be saved.
fn stash(git: Git) -> Outcome<bool> {
    trace!("sync::stash: git={git:?}");
    let status = git.run(&["status", "--porcelain", "--untracked-files=all"])?;
    let changed = !status.trim().is_empty();
    if changed {
        git.run(&["stash", "push", "--include-untracked", "-m", "phrase-automation autopull"])?;
    }
    trace!("sync::stash: result={changed}");
    Ok(changed)
}

/// Bring back changes from `stash`, combining them with the merged notes.
///
/// Parameters: git - the repository.
/// Returns: unit, or why the changes remain in Git's stash.
fn restore(git: Git) -> Outcome<()> {
    trace!("sync::restore: git={git:?}");
    if let Err(error) = git.run(&["stash", "pop"]) {
        let paths = conflicts::list(git);
        if paths.is_empty() {
            return Err(format!("local changes remain in git stash: {error}"));
        }
        // While a stash is applied, stage 3 holds the uncommitted version.
        conflicts::resolve(git, &paths, &Sides { base: ":2", other: ":3", files: "--theirs" })?;
        git.run(&["stash", "drop"])?;
    }
    trace!("sync::restore: result=()");
    Ok(())
}

/// Merge the remote branch, and undo the merge if it cannot be completed.
///
/// Parameters: git - the repository.
/// Returns: whether conflicts were resolved, or why nothing was merged.
fn fetch_and_merge(git: Git) -> Outcome<bool> {
    trace!("sync::fetch_and_merge: git={git:?}");
    let Some(branch) = git.value(&["symbolic-ref", "--short", "HEAD"]) else {
        eprintln!("pa: notes were not pulled: no branch is checked out");
        trace!("sync::fetch_and_merge: result=false");
        return Ok(false);
    };
    let remote = git.value(&["config", "--get", &format!("branch.{branch}.remote")]);
    let remote = remote.unwrap_or_else(|| "origin".into());
    if remote == "." {
        eprintln!("pa: notes were not pulled: branch {branch} follows a local branch");
        trace!("sync::fetch_and_merge: result=false");
        return Ok(false);
    }
    git.run(&["fetch", "--prune", &remote, &branch])?;
    let upstream = format!("{remote}/{branch}");
    let result = match git.run(&["merge", "--no-edit", &upstream]) {
        Ok(_) => Ok(false),
        Err(error) => complete_merge(git, &upstream, error).map(|()| true),
    };
    if result.is_err() {
        // This fails harmlessly when Git refused to start the merge.
        let _ = git.run(&["merge", "--abort"]);
    }
    trace!("sync::fetch_and_merge: result={result:?}");
    result
}

/// Resolve a merge that stopped on conflicts and commit it.
///
/// Parameters: git - the repository; upstream - fetched branch; error - why the merge stopped.
/// Returns: unit, or why the merge must be undone.
fn complete_merge(git: Git, upstream: &str, error: String) -> Outcome<()> {
    trace!("sync::complete_merge: git={git:?} upstream={upstream} error={error}");
    let paths = conflicts::list(git);
    if paths.is_empty() {
        return Err(error);
    }
    conflicts::resolve(git, &paths, &Sides { base: "HEAD", other: upstream, files: "--ours" })?;
    git.run(&["commit", "-m", "Merge remote notes updates"])?;
    trace!("sync::complete_merge: result=()");
    Ok(())
}

/// Push the current branch when automatic pushes are enabled and the remote is private.
///
/// Parameters: config - repository settings.
/// Returns: unit when pushed or disabled, or why nothing was pushed.
fn upload(config: &Config) -> Outcome<()> {
    trace!("sync::upload: config={config:?}");
    if let Some(slug) = config.push_slug() {
        let git = Git(&config.repo_dir);
        if !git::is_private(git, &slug) {
            return Err("not pushed: GitHub did not confirm a private repository".into());
        }
        git.run(&["push", "--set-upstream", "origin", "HEAD"])?;
    }
    trace!("sync::upload: result=()");
    Ok(())
}
