//! Path rules that must match Python, because lock names are derived from them.

use crate::trace;
use std::collections::VecDeque;
use std::ffi::OsString;
use std::path::{Component, Path, PathBuf};

const MAX_LINKS: usize = 40;

/// Replace a leading `~` with the home directory.
///
/// Parameters: path - path as written by the user.
/// Returns: the expanded path.
pub fn expand_user(path: &Path) -> PathBuf {
    trace!("expand_user: path={}", path.display());
    let home = std::env::var_os("HOME").filter(|home| !home.is_empty());
    let result = match (path.strip_prefix("~"), home) {
        (Ok(rest), Some(home)) if rest.as_os_str().is_empty() => PathBuf::from(home),
        (Ok(rest), Some(home)) => PathBuf::from(home).join(rest),
        _ => path.to_path_buf(),
    };
    trace!("expand_user: result={}", result.display());
    result
}

/// Follow symbolic links, keeping names that do not exist yet.
///
/// Parameters: path - absolute or relative path.
/// Returns: the physical absolute path, or why the working directory is unknown.
pub fn resolve(path: &Path) -> std::io::Result<PathBuf> {
    trace!("resolve: path={}", path.display());
    let mut pending: VecDeque<OsString> = parts(&std::path::absolute(path)?);
    let mut result = PathBuf::from("/");
    let mut links = 0;
    while let Some(part) = pending.pop_front() {
        if part == ".." {
            result.pop();
            continue;
        }
        let candidate = result.join(&part);
        match std::fs::read_link(&candidate) {
            Ok(target) if links < MAX_LINKS => {
                links += 1;
                if target.is_absolute() {
                    result = PathBuf::from("/");
                }
                for (index, step) in parts(&target).into_iter().enumerate() {
                    pending.insert(index, step);
                }
            }
            _ => result = candidate,
        }
    }
    trace!("resolve: result={}", result.display());
    Ok(result)
}

/// Expand `~` and follow symbolic links.
///
/// Parameters: path - path as written by the user.
/// Returns: the physical path, or a description of the failure.
pub fn physical(path: &Path) -> super::Outcome<PathBuf> {
    trace!("physical: path={}", path.display());
    let result = resolve(&expand_user(path))
        .map_err(|error| format!("cannot resolve {}: {error}", path.display()));
    trace!("physical: result={result:?}");
    result
}

/// List the named steps of a path.
///
/// Parameters: path - path to split.
/// Returns: names and `..` steps, without the root or `.`.
fn parts(path: &Path) -> VecDeque<OsString> {
    trace!("parts: path={}", path.display());
    let result: VecDeque<OsString> = path
        .components()
        .filter(|part| matches!(part, Component::Normal(_) | Component::ParentDir))
        .map(|part| part.as_os_str().to_os_string())
        .collect();
    trace!("parts: count={}", result.len());
    result
}
