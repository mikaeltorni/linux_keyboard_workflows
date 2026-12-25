//! Lists the projects that have commits no remote has.

use super::unpushed::{self, Scope};
use super::{checkout, github, query};
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::path::{Path, PathBuf};

/// Projects examined at the same time.
const WORKERS: usize = 8;

/// A project of the notes.
#[derive(Deserialize)]
pub struct Project {
    name: String,
    path: Option<String>,
}

/// A project with commits to push.
#[derive(Serialize, Debug, PartialEq)]
pub struct Summary {
    name: String,
    path: PathBuf,
    identity: String,
    visibility: &'static str,
    branch: String,
    upstream: String,
    ahead: u64,
    behind: u64,
    latest: String,
    dirty: bool,
}

/// Describe one project.
///
/// Parameters: name - project name; folder - its checkout.
/// Returns: the summary, or nothing when every commit is on a remote.
fn summary(name: &str, folder: &Path) -> Option<Summary> {
    trace!("overview::summary: folder={}", folder.display());
    let path = folder.to_string_lossy();
    let Some(ahead) = unpushed::count(&path, Scope::AnyBranch).filter(|count| *count > 0) else {
        trace!("overview::summary: result=None");
        return None;
    };
    let ask = |arguments: &[&str], otherwise: &str| {
        query(folder, arguments)
            .filter(|text| !text.is_empty())
            .unwrap_or_else(|| otherwise.to_owned())
    };
    let upstream = ask(&["rev-parse", "--abbrev-ref", "@{upstream}"], "");
    let behind = if upstream.is_empty() {
        0
    } else {
        ask(&["rev-list", "--left-right", "--count", "@{upstream}...HEAD"], "")
            .split_whitespace()
            .next()
            .and_then(|count| count.parse().ok())
            .unwrap_or(0)
    };
    let newest = ["log", "--branches", "--not", "--remotes", "-1", "--format=%h %ci %s"];
    let result = Summary {
        name: name.to_owned(),
        path: folder.to_owned(),
        identity: github::origin(folder).unwrap_or_else(|| {
            folder.file_name().unwrap_or_default().to_string_lossy().into_owned()
        }),
        visibility: github::visibility(folder).unwrap_or("unknown"),
        branch: ask(&["branch", "--show-current"], "HEAD"),
        upstream: if upstream.is_empty() { "(none)".to_owned() } else { upstream },
        ahead,
        behind,
        latest: ask(&newest, "unavailable"),
        dirty: !ask(&["status", "--porcelain"], "").is_empty(),
    };
    trace!("overview::summary: result={result:?}");
    Some(result)
}

/// List the projects with commits to push. Nothing is fetched or changed.
///
/// Parameters: projects - projects of the notes; a folder counts once.
/// Returns: the summaries by name.
pub fn list(projects: &[Project]) -> Vec<Summary> {
    trace!("overview::list: projects={}", projects.len());
    let mut seen = HashSet::new();
    let folders: Vec<(&str, PathBuf)> = projects
        .iter()
        .filter_map(|project| Some((project.name.as_str(), checkout(project.path.as_deref()?)?)))
        .filter(|(_, folder)| seen.insert(folder.clone()))
        .collect();
    let size = folders.len().div_ceil(WORKERS).max(1);
    let mut result: Vec<Summary> = std::thread::scope(|scope| {
        let workers: Vec<_> = folders
            .chunks(size)
            .map(|part| {
                scope.spawn(move || {
                    part.iter()
                        .filter_map(|(name, folder)| summary(name, folder))
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        workers.into_iter().flat_map(|worker| worker.join().unwrap_or_default()).collect()
    });
    result.sort_by_cached_key(|item| item.name.to_lowercase());
    trace!("overview::list: result={}", result.len());
    result
}
