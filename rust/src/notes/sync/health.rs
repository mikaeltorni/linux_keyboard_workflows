//! Repair of a notes repository damaged by an interrupted write.

use super::super::Outcome;
use super::git::Git;
use crate::trace;
use std::path::{Path, PathBuf};

/// Check the repository, and fetch objects that an interrupted write left empty.
///
/// Parameters: git - the repository.
/// Returns: unit when Git can read every object it needs, or what is wrong.
pub fn ensure(git: Git) -> Outcome<()> {
    trace!("health::ensure: git={git:?}");
    if let Err(problem) = check(git) {
        repair(git).map_err(|error| format!("{problem}; repair failed: {error}"))?;
        check(git)?;
    }
    trace!("health::ensure: result=()");
    Ok(())
}

/// Check that the current commit and everything it refers to can be read.
///
/// Parameters: git - the repository.
/// Returns: unit, or Git's complaint.
fn check(git: Git) -> Outcome<()> {
    trace!("health::check: git={git:?}");
    git.run(&["rev-parse", "--verify", "HEAD^{commit}"])?;
    git.run(&["fsck", "--connectivity-only", "--no-dangling"])?;
    trace!("health::check: result=()");
    Ok(())
}

/// Set empty objects aside and fetch the branch again.
///
/// Parameters: git - the repository.
/// Returns: unit once fetched, or why it could not be.
fn repair(git: Git) -> Outcome<()> {
    trace!("health::repair: git={git:?}");
    let branch = git.value(&["symbolic-ref", "--short", "HEAD"]).ok_or("no branch")?;
    let setting = |name: &str| git.value(&["config", "--get", &format!("branch.{branch}.{name}")]);
    let (remote, merge) = setting("remote").zip(setting("merge")).ok_or("no upstream branch")?;
    let name = merge.strip_prefix("refs/heads/").unwrap_or(&merge);
    let source = match merge.starts_with("refs/") {
        true => merge.clone(),
        false => format!("refs/heads/{merge}"),
    };
    set_aside_empty_objects(&git.0.join(".git"))?;
    git.run(&["fetch", "--force", &remote, &format!("+{source}:refs/remotes/{remote}/{name}")])?;
    trace!("health::repair: result=()");
    Ok(())
}

/// Move empty object files out of the way, because Git does not replace them.
///
/// Parameters: metadata - the repository's `.git` folder.
/// Returns: unit, or why a file could not be moved.
fn set_aside_empty_objects(metadata: &Path) -> Outcome<()> {
    trace!("health::set_aside_empty_objects: metadata={}", metadata.display());
    let destination = metadata.join("phrase-automation-corrupt-objects");
    for (prefix, folder) in entries(&metadata.join("objects")) {
        if !is_hex(&prefix, 2) || !folder.is_dir() {
            continue;
        }
        for (name, object) in entries(&folder) {
            let empty = object.metadata().is_ok_and(|data| data.is_file() && data.len() == 0);
            if is_hex(&name, 38) && empty {
                let describe = |error| format!("cannot move {}: {error}", object.display());
                std::fs::create_dir_all(&destination).map_err(describe)?;
                std::fs::rename(&object, unused(&destination, &format!("{prefix}{name}")))
                    .map_err(describe)?;
            }
        }
    }
    trace!("health::set_aside_empty_objects: result=()");
    Ok(())
}

/// List a folder.
///
/// Parameters: folder - folder to read.
/// Returns: names and paths, or nothing when it cannot be read.
fn entries(folder: &Path) -> Vec<(String, PathBuf)> {
    trace!("health::entries: folder={}", folder.display());
    let result: Vec<(String, PathBuf)> = std::fs::read_dir(folder)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| (entry.file_name().to_string_lossy().into_owned(), entry.path()))
        .collect();
    trace!("health::entries: count={}", result.len());
    result
}

/// Report whether a name is part of an object id.
///
/// Parameters: name - file name; length - expected length.
/// Returns: whether it has that many lowercase hexadecimal digits.
fn is_hex(name: &str, length: usize) -> bool {
    trace!("health::is_hex: name={name} length={length}");
    let digit = |byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f');
    let result = name.len() == length && name.bytes().all(digit);
    trace!("health::is_hex: result={result}");
    result
}

/// Choose a file name that is not taken.
///
/// Parameters: folder - destination folder; name - preferred name.
/// Returns: the preferred path, or one with a number added.
fn unused(folder: &Path, name: &str) -> PathBuf {
    trace!("health::unused: folder={} name={name}", folder.display());
    let numbered = (1..).map(|number| folder.join(format!("{name}.{number}")));
    let mut candidates = std::iter::once(folder.join(name)).chain(numbered);
    let result = candidates.find(|path| !path.exists()).unwrap_or_else(|| folder.join(name));
    trace!("health::unused: result={}", result.display());
    result
}
