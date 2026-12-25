//! Counts commits that a remote or the main branch does not have yet.

use super::{checkout, query};
use crate::trace;
use serde::Deserialize;

/// Which commits to count.
#[derive(Deserialize, Debug, Clone, Copy)]
#[serde(rename_all = "snake_case")]
pub enum Scope {
    /// On the checked-out branch, missing from the remote branch it follows.
    Upstream,
    /// On any local branch, missing from every remote branch.
    AnyBranch,
    /// On any local branch, missing from local `main` and `master`.
    OffMain,
    /// On local `main` or `master`, missing from every remote branch.
    MainBranch,
}

/// Count commits of a project.
///
/// Parameters: path - project path; scope - which commits to count.
/// Returns: the count, or nothing when there is no checkout or nothing to compare with.
pub fn count(path: &str, scope: Scope) -> Option<u64> {
    trace!("unpushed::count: path={path} scope={scope:?}");
    let folder = checkout(path)?;
    let mains = match scope {
        Scope::OffMain | Scope::MainBranch => {
            let names = query(&folder, &["for-each-ref", "--format=%(refname)", "refs/heads/main", "refs/heads/master"])?;
            // Git also lists branches below these names, such as `main/old`.
            let names: Vec<_> = names
                .lines()
                .filter(|name| ["refs/heads/main", "refs/heads/master"].contains(name))
                .map(str::to_owned)
                .collect();
            if names.is_empty() {
                return None;
            }
            names
        }
        _ => Vec::new(),
    };
    let mains = mains.iter().map(String::as_str);
    let mut arguments = vec!["rev-list", "--count"];
    match scope {
        Scope::Upstream => arguments.push("@{upstream}..HEAD"),
        Scope::AnyBranch => arguments.extend(["--branches", "--not", "--remotes"]),
        Scope::OffMain => arguments.extend(["--branches", "--not"].into_iter().chain(mains)),
        Scope::MainBranch => arguments.extend(mains.chain(["--not", "--remotes"])),
    }
    let result = query(&folder, &arguments)?.parse().ok();
    trace!("unpushed::count: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Count every scope in a repository whose branches share commits.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn counts_each_scope() {
        trace!("counts_each_scope: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        let path = folder.to_str().unwrap();
        let counts = || [Scope::Upstream, Scope::AnyBranch, Scope::OffMain, Scope::MainBranch].map(|scope| count(path, scope));
        assert_eq!(counts(), [None, Some(1), Some(0), Some(1)]);
        git(root.path(), &["init", "-q", "--bare", "remote"]);
        git(&folder, &["remote", "add", "origin", "../remote"]);
        git(&folder, &["push", "-q", "-u", "origin", "master"]);
        assert_eq!(counts(), [Some(0), Some(0), Some(0), Some(0)]);
        git(&folder, &["commit", "-q", "--allow-empty", "-m", "Main work"]);
        git(&folder, &["switch", "-qc", "side"]);
        git(&folder, &["commit", "-q", "--allow-empty", "-m", "Side work"]);
        git(&folder, &["branch", "side-copy"]);
        assert_eq!(counts(), [None, Some(2), Some(1), Some(1)]);
        git(&folder, &["switch", "-q", "--detach"]);
        git(&folder, &["branch", "-D", "master"]);
        git(&folder, &["branch", "main/old"]);
        assert_eq!(counts(), [None, Some(2), None, None]);
        assert_eq!(count(root.path().to_str().unwrap(), Scope::AnyBranch), None);
        trace!("counts_each_scope: result=()");
    }
}
