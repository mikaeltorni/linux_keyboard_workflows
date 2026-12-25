//! Matches GitHub repositories with folders on this computer.
use super::remote::{newest_first, Repo};
use crate::notes::paths::{expand_user, resolve};
use crate::project::github;
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

/// Folders examined at the same time.
const WORKERS: usize = 8;
/// Seconds that a time may lie in the future before it counts as wrong.
const AHEAD: f64 = 86_400.0;
/// Oldest believable age in seconds.
const OLDEST: f64 = 40.0 * 365.0 * 86_400.0;

/// A project of the notes, with the folder it is linked to.
#[derive(Deserialize, Debug)]
pub struct Project {
    id: String,
    name: String,
    path: Option<String>,
}

/// One row of the clone menu.
#[derive(Serialize, Debug, PartialEq)]
pub struct Row {
    repo: Repo,
    local_path: Option<String>,
    local_relative: Option<String>,
    linked_project_ids: Vec<String>,
    linked_project_names: Vec<String>,
    activity_age_seconds: Option<f64>,
    primary_age_seconds: Option<f64>,
}

/// A repository chosen for cloning, and its folder when it already has one.
#[derive(Deserialize, Debug)]
pub struct Choice {
    name: String,
    full_name: String,
    default_branch: String,
    local_path: Option<String>,
}

/// What happens to a chosen repository.
#[derive(Serialize, Deserialize, Debug, PartialEq)]
pub struct Item {
    pub full_name: String,
    pub name: String,
    pub default_branch: String,
    pub target_path: String,
    pub action: String,
    pub reason: String,
}

/// Work out an age.
///
/// Parameters: time - seconds since 1970; now - current time.
/// Returns: the age in seconds, or nothing when the time cannot be right.
fn age(time: Option<f64>, now: f64) -> Option<f64> {
    trace!("local::age: time={time:?} now={now}");
    // Larger values are milliseconds.
    let time = time.map(|time| if time > 1e12 { time / 1000.0 } else { time });
    let result = time.filter(|time| *time <= now + AHEAD).map(|time| (now - time).max(0.0)).filter(|age| *age <= OLDEST);
    trace!("local::age: result={result:?}");
    result
}

/// Follow links in the projects folder.
///
/// Parameters: root - folder as configured.
/// Returns: its physical path.
fn physical(root: &Path) -> PathBuf {
    trace!("local::physical: root={}", root.display());
    let root = expand_user(root);
    let result = resolve(&root).unwrap_or(root);
    trace!("local::physical: result={}", result.display());
    result
}

/// Find the checkouts directly inside the projects folder.
///
/// Parameters: root - projects folder.
/// Returns: folders by lower-case name, and by lower-case OWNER/NAME of their origin.
fn checkouts(root: &Path) -> (HashMap<String, PathBuf>, HashMap<String, PathBuf>) {
    trace!("local::checkouts: root={}", root.display());
    let entries = std::fs::read_dir(root).into_iter().flatten().flatten();
    let mut folders: Vec<PathBuf> = entries.map(|entry| entry.path()).filter(|path| path.join(".git").exists()).collect();
    folders.sort();
    let size = folders.len().div_ceil(WORKERS).max(1);
    let slugs: Vec<Option<String>> = std::thread::scope(|scope| {
        let read = |part: &[PathBuf]| part.iter().map(|path| github::origin(path)).collect::<Vec<_>>();
        let workers: Vec<_> = folders.chunks(size).map(|part| (part.len(), scope.spawn(move || read(part)))).collect();
        workers.into_iter().flat_map(|(count, worker)| worker.join().unwrap_or_else(|_| vec![None; count])).collect()
    });
    let (mut by_name, mut by_slug) = (HashMap::new(), HashMap::<String, PathBuf>::new());
    for (path, slug) in folders.into_iter().zip(slugs) {
        let name = path.file_name().unwrap_or_default().to_string_lossy().to_lowercase();
        if let Some(slug) = slug.map(|slug| slug.to_lowercase()) {
            // The folder with the name of the repository wins over renamed copies.
            if !by_slug.contains_key(&slug) || slug.ends_with(&format!("/{name}")) {
                by_slug.insert(slug, path.clone());
            }
        }
        by_name.entry(name).or_insert(path);
    }
    trace!("local::checkouts: names={} slugs={}", by_name.len(), by_slug.len());
    (by_name, by_slug)
}

/// Collect the projects linked to each folder.
///
/// Parameters: projects - projects of the notes.
/// Returns: project ids and names by folder, with and without followed links.
fn links(projects: &[Project]) -> HashMap<PathBuf, Vec<(&str, &str)>> {
    trace!("local::links: projects={}", projects.len());
    let mut result: HashMap<PathBuf, Vec<(&str, &str)>> = HashMap::new();
    for project in projects {
        let Some(path) = project.path.as_deref().filter(|path| !path.is_empty()) else { continue };
        let name = if project.name.is_empty() { &project.id } else { &project.name };
        let path = expand_user(Path::new(path));
        let real = resolve(&path).ok().filter(|real| *real != path);
        for key in [Some(path), real].into_iter().flatten() {
            let linked = result.entry(key).or_default();
            if !linked.contains(&(&project.id, name)) {
                linked.push((&project.id, name));
            }
        }
    }
    trace!("local::links: result={}", result.len());
    result
}

/// Build the rows of the clone menu.
///
/// Parameters: repos - repositories on GitHub; root - projects folder; projects - projects of
/// the notes; now - current time.
/// Returns: one row per repository, newest first.
pub fn rows(mut repos: Vec<Repo>, root: &Path, projects: &[Project], now: f64) -> Vec<Row> {
    trace!("local::rows: repos={} root={} projects={} now={now}", repos.len(), root.display(), projects.len());
    let root = physical(root);
    let (by_name, by_slug) = checkouts(&root);
    let links = links(projects);
    newest_first(&mut repos);
    let result: Vec<Row> = repos.into_iter().map(|repo| {
        let found = by_name.get(&repo.name.to_lowercase()).or_else(|| by_slug.get(&repo.full_name.to_lowercase()));
        let target = root.join(&repo.name);
        // A linked folder counts as present even when it is not a checkout.
        let local = found.cloned().or_else(|| (links.contains_key(&target) && target.is_dir()).then(|| target.clone()));
        let mut linked = Vec::new();
        let place = local.clone().unwrap_or(target);
        for path in [Some(place.clone()), resolve(&place).ok()].into_iter().flatten() {
            for project in links.get(&path).into_iter().flatten() {
                if !linked.contains(project) {
                    linked.push(*project);
                }
            }
        }
        Row {
            local_relative: local.as_ref().and_then(|path| path.file_name()).map(|name| name.to_string_lossy().into_owned()),
            local_path: local.map(|path| path.to_string_lossy().into_owned()),
            linked_project_ids: linked.iter().map(|(id, _)| id.to_string()).collect(),
            linked_project_names: linked.iter().map(|(_, name)| name.to_string()).collect(),
            activity_age_seconds: age(repo.pushed_at, now),
            primary_age_seconds: age(repo.primary_committed_at, now),
            repo,
        }
    }).collect();
    trace!("local::rows: length={}", result.len());
    result
}

/// Decide what to clone, and where.
///
/// Parameters: choices - chosen repositories; root - projects folder.
/// Returns: one item per choice; a folder that exists is never cloned over.
pub fn plan(choices: Vec<Choice>, root: &Path) -> Vec<Item> {
    trace!("local::plan: choices={} root={}", choices.len(), root.display());
    let root = physical(root);
    let result: Vec<Item> = choices.into_iter().map(|choice| {
        let target = root.join(&choice.name);
        let present = choice.local_path.is_some() || target.symlink_metadata().is_ok();
        Item {
            target_path: target.to_string_lossy().into_owned(),
            action: if present { "skip" } else { "clone" }.into(),
            reason: if present { "already present" } else { "" }.into(),
            default_branch: if choice.default_branch.is_empty() { "main".into() } else { choice.default_branch },
            full_name: choice.full_name,
            name: choice.name,
        }
    }).collect();
    trace!("local::plan: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::project::fixture::{git, repository};

    /// Match checkouts by name and by origin, and linked folders without Git.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn matches_local_folders() {
        trace!("matches_local_folders: parameters=none");
        let root = tempfile::tempdir().unwrap();
        for (name, origin) in [("App", "acme/other"), ("renamed", "Acme/moved"), ("aaa", "acme/twin"), ("twin", "acme/twin")] {
            repository(&root.path().join(name));
            git(&root.path().join(name), &["remote", "add", "origin", &format!("git@github.com:{origin}.git")]);
        }
        std::fs::create_dir(root.path().join("linked")).unwrap();
        std::fs::create_dir(root.path().join("plain")).unwrap();
        let project = |id: &str, folder: &str| Project { id: id.into(), name: id.to_uppercase(), path: Some(root.path().join(folder).to_string_lossy().into()) };
        let projects = [project("a", "App"), project("b", "linked"), project("c", "missing"), Project { id: "d".into(), name: String::new(), path: None }];
        let names = ["app", "moved", "twin", "linked", "plain", "missing"];
        let repos = names.iter().enumerate().map(|(index, name)| Repo::sample(name, Some(100.0 - index as f64))).collect();
        let rows = rows(repos, root.path(), &projects, 200.0);
        let found: Vec<_> = rows.iter().map(|row| (row.local_relative.as_deref(), row.linked_project_names.join(","))).collect();
        assert_eq!(found, [
            (Some("App"), "A".into()), (Some("renamed"), "".into()), (Some("twin"), "".into()),
            (Some("linked"), "B".into()), (None, "".into()), (None, "C".into()),
        ]);
        assert_eq!((rows[0].activity_age_seconds, rows[0].primary_age_seconds), (Some(100.0), None));
        let choice = |name: &str, local: Option<&str>| Choice { name: name.into(), full_name: format!("acme/{name}"), default_branch: String::new(), local_path: local.map(Into::into) };
        let plan = plan(vec![choice("moved", Some("x")), choice("plain", None), choice("new", None)], root.path());
        assert_eq!(plan.iter().map(|item| item.action.as_str()).collect::<Vec<_>>(), ["skip", "skip", "clone"]);
        assert_eq!((plan[2].default_branch.as_str(), plan[2].reason.as_str()), ("main", ""));
        trace!("matches_local_folders: result=()");
    }

    /// Drop times that cannot be right and accept milliseconds.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn checks_ages() {
        trace!("checks_ages: parameters=none");
        let now = 1_800_000_001.0;
        assert_eq!(age(Some(1_800_000_000_000.0), now), Some(1.0));
        assert_eq!(age(Some(now + 60.0), now), Some(0.0));
        assert_eq!((age(Some(0.0), now), age(Some(now + 90_000.0), now), age(None, now)), (None, None, None));
        trace!("checks_ages: result=()");
    }
}
