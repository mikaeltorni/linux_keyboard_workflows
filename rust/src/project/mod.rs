//! Facts about the Git checkouts that projects are linked to.

pub mod changes;
pub mod commits;
pub mod discovery;
pub mod github;
pub mod overview;
pub mod policy;
pub mod push;
pub mod targets;
pub mod unpushed;
pub mod worktrees;

use crate::notes::paths::expand_user;
use crate::review::git;
use crate::trace;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Longest wait for one Git command, so a hung command cannot hold up a menu.
const GIT_LIMIT: Duration = Duration::from_secs(1);

/// Find the checkout a project path names.
///
/// Parameters: path - project path, which may start with `~`.
/// Returns: the resolved folder, or nothing when it is not a Git checkout.
pub fn checkout(path: &str) -> Option<PathBuf> {
    trace!("project::checkout: path={path}");
    let path = path.trim();
    let expanded = expand_user(Path::new(path));
    // A linked worktree has a `.git` file instead of a folder.
    let result = (!path.is_empty())
        .then(|| expanded.canonicalize().ok())
        .flatten()
        .filter(|folder| folder.is_dir() && folder.join(".git").exists());
    trace!("project::checkout: result={result:?}");
    result
}

/// Run a Git command and read its answer as text.
///
/// Parameters: folder - checkout; arguments - Git operands.
/// Returns: trimmed output, or nothing when Git failed or took too long.
pub(crate) fn query(folder: &Path, arguments: &[&str]) -> Option<String> {
    trace!("project::query: folder={} arguments={arguments:?}", folder.display());
    let output = git::run(folder, arguments, GIT_LIMIT).ok()?;
    let result = String::from_utf8_lossy(&output).trim().to_owned();
    trace!("project::query: length={}", result.len());
    Some(result)
}

#[cfg(test)]
pub(crate) mod fixture {
    use crate::trace;
    use std::path::Path;
    use std::process::Command;

    /// Run Git in a test repository with a fixed identity and no user settings.
    ///
    /// Parameters: folder - repository; arguments - Git operands.
    /// Returns: nothing; a failing command fails the test.
    pub fn git(folder: &Path, arguments: &[&str]) {
        trace!("fixture::git: arguments={arguments:?}");
        let done = Command::new("git")
            .args(["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"])
            .args(arguments)
            .current_dir(folder)
            .env("GIT_CONFIG_GLOBAL", "/dev/null")
            .env("GIT_COMMITTER_DATE", "2030-01-01T00:00:00Z")
            .output()
            .unwrap();
        assert!(done.status.success(), "{arguments:?}: {}", String::from_utf8_lossy(&done.stderr));
        trace!("fixture::git: result=()");
    }

    /// Create a repository with one committed two-line file.
    ///
    /// Parameters: folder - new repository.
    /// Returns: nothing.
    pub fn repository(folder: &Path) {
        trace!("fixture::repository: folder={}", folder.display());
        std::fs::create_dir_all(folder).unwrap();
        git(folder, &["init", "-q", "-b", "master"]);
        std::fs::write(folder.join("file.txt"), "one\ntwo\n").unwrap();
        git(folder, &["add", "."]);
        git(folder, &["commit", "-qm", "First commit"]);
        trace!("fixture::repository: result=()");
    }
}
