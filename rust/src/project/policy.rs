//! Knows which checkouts belong to the local mt_stack, whose sessions require a review.
//!
//! Membership comes from manifests, not from the source addresses alone, because a
//! manifest can also list helper folders that are no projects of the stack.
use super::{discovery, github};
use crate::notes::paths::expand_user;
use crate::trace;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, PoisonError};
use std::time::SystemTime;

/// The public checkout may sit beside the older private archive.
const HUBS: [&str; 2] = ["mt_stack", "mt_stack_public"];
/// Files in a hub that list its projects.
const MANIFESTS: [&str; 2] = ["workstation.json", "repositories.json"];

/// The checkouts of the stack.
#[derive(Debug, Default)]
struct Members {
    /// Required default branch by checkout; empty text means it is detected.
    branches: BTreeMap<PathBuf, String>,
    /// Every path that names a member, including links.
    known: BTreeSet<PathBuf>,
}

/// Change times of every file that the answer depends on.
type Revision = Vec<(PathBuf, Option<SystemTime>)>;

/// The last answer, which stays valid while its files are unchanged.
static LAST: Mutex<Option<(Revision, Arc<Members>)>> = Mutex::new(None);

/// Make a path absolute and follow its links where it exists.
///
/// Parameters: path - path as configured.
/// Returns: the resolved path.
fn resolve(path: &Path) -> PathBuf {
    trace!("policy::resolve: path={}", path.display());
    let path = expand_user(path);
    let result = path.canonicalize().or_else(|_| std::path::absolute(&path)).unwrap_or(path);
    trace!("policy::resolve: result={}", result.display());
    result
}

/// Read the rows of every manifest and find renamed checkouts by their origin.
///
/// Parameters: projects - folder of all checkouts; manifests - files in reading order.
/// Returns: the members.
fn load(projects: &Path, manifests: &[PathBuf]) -> Members {
    trace!("policy::load: projects={} manifests={manifests:?}", projects.display());
    let mut result = Members::default();
    let mut absent: HashMap<String, PathBuf> = HashMap::new();
    for manifest in manifests {
        let rows = std::fs::read(manifest).ok().and_then(|text| serde_json::from_slice(&text).ok());
        let Some(Value::Array(rows)) = rows else { continue };
        if let Some(hub) = manifest.parent() {
            result.branches.insert(resolve(hub), "master".into());
        }
        for row in rows {
            let Some(name) = row["name"].as_str() else { continue };
            // Only a plain folder name may select a checkout.
            if Path::new(name).file_name().and_then(|own| own.to_str()) != Some(name) {
                continue;
            }
            let location = projects.join(name);
            let path = resolve(&location);
            result.known.insert(location);
            match row["branch"].as_str() {
                Some(branch) if !branch.is_empty() => {
                    result.branches.insert(path.clone(), branch.to_owned());
                }
                _ => {
                    result.branches.entry(path.clone()).or_default();
                }
            }
            if let Some(slug) = row["source"].as_str().and_then(github::slug) {
                if !path.join(".git").exists() {
                    absent.insert(slug.to_lowercase(), path);
                }
            }
        }
    }
    if !absent.is_empty() {
        for entry in std::fs::read_dir(projects).into_iter().flatten().flatten() {
            let path = resolve(&entry.path());
            if result.branches.contains_key(&path) || !path.join(".git").exists() {
                continue;
            }
            let Some(slug) = github::origin(&path) else { continue };
            if let Some(expected) = absent.get(&slug.to_lowercase()) {
                let branch = result.branches.get(expected).cloned().unwrap_or_default();
                result.branches.insert(path, branch);
                result.known.insert(entry.path());
            }
        }
    }
    result.known.extend(result.branches.keys().cloned());
    trace!("policy::load: result={result:?}");
    result
}

/// Read the current members, again only after a manifest or the projects folder changed.
///
/// Parameters: none.
/// Returns: the members.
fn members() -> Arc<Members> {
    trace!("policy::members: parameters=none");
    let folder = std::env::var_os("MT_STACK_PROJECTS_DIR").filter(|text| !text.is_empty());
    let projects = resolve(Path::new(&folder.unwrap_or_else(|| "~/projects".into())));
    let manifests: Vec<PathBuf> =
        HUBS.iter().flat_map(|hub| MANIFESTS.map(|name| projects.join(hub).join(name))).collect();
    let revision: Revision = std::iter::once(&projects)
        .chain(&manifests)
        .map(|path| (path.clone(), path.metadata().and_then(|facts| facts.modified()).ok()))
        .collect();
    let known = LAST.lock().unwrap_or_else(PoisonError::into_inner).clone();
    let result = match known {
        Some((seen, members)) if seen == revision => members,
        _ => {
            // Git runs without the lock, so a slow repository does not stop the overlay.
            let fresh = Arc::new(load(&projects, &manifests));
            *LAST.lock().unwrap_or_else(PoisonError::into_inner) = Some((revision, fresh.clone()));
            fresh
        }
    };
    trace!("policy::members: result={}", result.branches.len());
    result
}

/// List the checkouts of the stack.
///
/// Parameters: none.
/// Returns: their resolved paths.
pub fn list() -> Vec<PathBuf> {
    trace!("policy::list: parameters=none");
    let result: Vec<PathBuf> = members().branches.keys().cloned().collect();
    trace!("policy::list: result={result:?}");
    result
}

/// Find the default branch that a manifest requires.
///
/// Parameters: primary - primary checkout.
/// Returns: the branch, or empty text to detect it.
pub fn declared(primary: &str) -> String {
    trace!("policy::declared: primary={primary}");
    let result = if primary.is_empty() {
        String::new()
    } else {
        members().branches.get(&resolve(Path::new(primary))).cloned().unwrap_or_default()
    };
    trace!("policy::declared: result={result}");
    result
}

/// Tell whether a checkout or its primary checkout belongs to the stack.
///
/// Parameters: path - checkout, or empty text when unknown.
/// Returns: whether its sessions require a review.
pub fn required(path: &str) -> bool {
    trace!("policy::required: path={path}");
    let result = !path.is_empty() && {
        let checkout = resolve(Path::new(path));
        let members = members();
        members.branches.contains_key(&checkout)
            || discovery::primary(&checkout)
                .is_some_and(|primary| members.branches.contains_key(&resolve(&primary)))
    };
    trace!("policy::required: result={result}");
    result
}

/// Look a path up in the last answer, without reading files or running Git.
///
/// Parameters: path - configured project path.
/// Returns: whether it is a known member.
pub fn is_known(path: &str) -> bool {
    trace!("policy::is_known: path={path}");
    let known = LAST.lock().unwrap_or_else(PoisonError::into_inner).clone();
    let result = !path.is_empty()
        && std::path::absolute(expand_user(Path::new(path)))
            .is_ok_and(|path| known.is_some_and(|(_, members)| members.known.contains(&path)));
    trace!("policy::is_known: result={result}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::project::fixture::{git, repository};

    /// Rows declare branches, unsafe names are ignored and a renamed checkout is found.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reads_manifests() {
        trace!("reads_manifests: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let projects = root.path().canonicalize().unwrap();
        let hub = projects.join("mt_stack");
        std::fs::create_dir(&hub).unwrap();
        for (name, origin) in [("old", "git@github.com:Acme/new.git"), ("other", "git@github.com:else/new.git")] {
            repository(&projects.join(name));
            git(&projects.join(name), &["remote", "add", "origin", origin]);
        }
        let manifest = hub.join("workstation.json");
        let rows = r#"[{"name": "new", "branch": "main", "source": "https://github.com/acme/new"},
            {"name": "plain"}, {"name": "../escape"}, {"name": ".."}, {"name": ""}, 7]"#;
        std::fs::write(&manifest, rows).unwrap();
        let found = load(&projects, &[manifest.clone(), hub.join("absent.json")]);
        let expected = [("mt_stack", "master"), ("new", "main"), ("old", "main"), ("plain", "")];
        let expected: BTreeMap<PathBuf, String> =
            expected.iter().map(|(name, branch)| (projects.join(name), branch.to_string())).collect();
        assert_eq!(found.branches, expected);
        std::fs::write(&manifest, "not JSON").unwrap();
        assert!(load(&projects, &[manifest]).branches.is_empty());
        trace!("reads_manifests: result=()");
    }
}
