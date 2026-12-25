//! Tells a project's primary checkout from its linked worktrees.

use super::query;
use crate::trace;
use std::collections::BTreeSet;
use std::path::{Path, PathBuf};

/// Follow links in a path, or keep the path when it does not exist.
///
/// Parameters: path - path to follow.
/// Returns: the real path.
fn real(path: &Path) -> PathBuf {
    trace!("worktrees::real: path={}", path.display());
    let result = path.canonicalize().unwrap_or_else(|_| path.to_path_buf());
    trace!("worktrees::real: result={}", result.display());
    result
}

/// Tell whether a folder is the primary checkout.
///
/// A linked worktree shares the common Git folder but has its own Git folder.
/// When Git cannot report them, only a real `.git` folder counts as primary.
///
/// Parameters: folder - project folder.
/// Returns: whether the folder is the primary checkout.
pub fn is_primary(folder: &Path) -> bool {
    trace!("worktrees::is_primary: folder={}", folder.display());
    let own = query(folder, &["rev-parse", "--absolute-git-dir"]);
    let common = query(folder, &["rev-parse", "--git-common-dir"]);
    let result = match (own, common) {
        (Some(own), Some(common)) if !own.is_empty() && !common.is_empty() => {
            real(&folder.join(own)) == real(&folder.join(common))
        }
        _ => folder.join(".git").is_dir(),
    };
    trace!("worktrees::is_primary: result={result}");
    result
}

/// List the branches checked out in the other worktrees of a project.
///
/// Parameters: folder - project folder.
/// Returns: the branch names, or nothing when Git cannot report them.
pub fn linked_branches(folder: &Path) -> Option<BTreeSet<String>> {
    trace!("worktrees::linked_branches: folder={}", folder.display());
    let output =
        query(folder, &["worktree", "list", "--porcelain"]).filter(|text| !text.is_empty())?;
    let own = real(folder);
    let result: BTreeSet<String> = output
        .split("\n\n")
        .filter_map(|record| {
            let field = |name: &str| record.lines().find_map(|line| line.strip_prefix(name));
            let path = field("worktree ")?;
            let branch = field("branch refs/heads/")?;
            (real(Path::new(path)) != own).then(|| branch.to_owned())
        })
        .collect();
    trace!("worktrees::linked_branches: result={result:?}");
    Some(result)
}

#[cfg(test)]
mod tests {
    use super::super::fixture::{git, repository};
    use super::*;

    /// Tell a linked worktree and its branch from the primary checkout.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn separates_linked_worktrees() {
        trace!("separates_linked_worktrees: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let folder = root.path().join("app");
        repository(&folder);
        git(&folder, &["worktree", "add", "-q", "-b", "task/a", "../linked"]);
        let linked = root.path().join("linked");
        assert!(is_primary(&folder));
        assert!(!is_primary(&linked));
        assert!(!is_primary(root.path()));
        let names = |path: &Path| linked_branches(path).map(Vec::from_iter);
        assert_eq!(names(&folder), Some(vec!["task/a".to_owned()]));
        assert_eq!(names(&linked), Some(vec!["master".to_owned()]));
        assert_eq!(names(root.path()), None);
        trace!("separates_linked_worktrees: result=()");
    }
}
