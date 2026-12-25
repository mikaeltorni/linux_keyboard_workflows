//! Keeps the last repository list of each owner on disk.
use super::document;
use super::remote::{newest_first, Repo};
use crate::notes::file;
use crate::settings;
use crate::trace;
use serde_json::{json, Map, Value};
use std::path::{Path, PathBuf};

/// Seconds that a stored list counts as current.
const FRESH: f64 = 30.0 * 60.0;

/// Locate the stored lists.
///
/// Parameters: none.
/// Returns: the file.
pub fn path() -> PathBuf {
    trace!("cache::path: parameters=none");
    let result = settings::folder().join("clone_repos_cache.json");
    trace!("cache::path: result={}", result.display());
    result
}

/// Tell whether a stored list is still current.
///
/// Parameters: fetched - time of the list; now - current time.
/// Returns: whether it can be shown without asking GitHub.
pub fn fresh(fetched: f64, now: f64) -> bool {
    trace!("cache::fresh: fetched={fetched} now={now}");
    let result = now - fetched <= FRESH;
    trace!("cache::fresh: result={result}");
    result
}

/// Read the stored list of an owner.
///
/// Parameters: path - file with the lists; owner - its name in any case.
/// Returns: the repositories, newest first, and the time of the list.
pub fn read(path: &Path, owner: &str) -> Option<(Vec<Repo>, f64)> {
    trace!("cache::read: path={} owner={owner}", path.display());
    let document = document(path);
    let owners = document.get("owners")?.as_object()?;
    let entry = owners.get(owner).filter(|entry| entry.is_object()).or_else(|| {
        let same = |(name, _): &(&String, &Value)| name.to_lowercase() == owner.to_lowercase();
        owners.iter().filter(|(_, entry)| entry.is_object()).find(same).map(|(_, entry)| entry)
    })?;
    let fetched = entry["fetched_at"].as_f64().unwrap_or(0.0);
    let mut repos: Vec<Repo> = match &entry["repos"] {
        Value::Array(items) => items.iter().filter_map(|item| Repo::deserialize_checked(item)).collect(),
        Value::Null => Vec::new(),
        _ => return None,
    };
    if repos.is_empty() && fetched <= 0.0 {
        return None;
    }
    newest_first(&mut repos);
    trace!("cache::read: length={} fetched={fetched}", repos.len());
    Some((repos, fetched))
}

/// Store the list of an owner and keep those of the others.
///
/// Parameters: path - file with the lists; owner - its name; repos - the list; fetched - its time.
/// Returns: unit, or why it could not be saved.
pub fn write(path: &Path, owner: &str, repos: &[Repo], fetched: f64) -> Result<(), String> {
    trace!("cache::write: path={} owner={owner} repos={} fetched={fetched}", path.display(), repos.len());
    let mut document = document(path);
    let mut owners: Map<String, Value> =
        document.get("owners").and_then(Value::as_object).cloned().unwrap_or_default();
    owners.retain(|name, _| name.to_lowercase() != owner.to_lowercase());
    owners.insert(owner.to_owned(), json!({"fetched_at": fetched, "repos": repos}));
    document.insert("owners".into(), Value::Object(owners));
    file::replace(path, ".tmp", &document)?;
    trace!("cache::write: result=()");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Return lists for owners in any case, sorted, and ignore damaged entries.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn stores_lists_per_owner() {
        trace!("stores_lists_per_owner: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("cache.json");
        assert_eq!(read(&path, "acme"), None);
        let repos = [Repo::sample("old", Some(1.0)), Repo::sample("unknown", None), Repo::sample("new", Some(2.0))];
        write(&path, "Acme", &repos, 50.0).unwrap();
        write(&path, "other", &[], 60.0).unwrap();
        write(&path, "acme", &repos, 70.0).unwrap();
        let (found, fetched) = read(&path, "ACME").unwrap();
        assert_eq!(found.iter().map(|repo| repo.name.as_str()).collect::<Vec<_>>(), ["new", "old", "unknown"]);
        assert_eq!(fetched, 70.0);
        assert_eq!(document(&path)["owners"].as_object().unwrap().len(), 2);
        assert_eq!(read(&path, "other"), Some((vec![], 60.0)));
        std::fs::write(&path, r#"{"owners": {"a": {"repos": "x"}, "b": 1, "c": {"fetched_at": 1, "repos": [1, {"name": ""}]}}}"#).unwrap();
        assert_eq!((read(&path, "a"), read(&path, "b"), read(&path, "c")), (None, None, Some((vec![], 1.0))));
        assert!(fresh(0.0, 1800.0) && !fresh(0.0, 1801.0));
        trace!("stores_lists_per_owner: result=()");
    }
}
