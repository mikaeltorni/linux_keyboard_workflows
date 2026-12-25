//! Remembers favourite owners and the last one used.
use super::document;
use crate::notes::file;
use crate::settings;
use crate::trace;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

/// Owner shown when none was chosen.
const DEFAULT: &str = "mikaeltorni";

/// Saved owners.
#[derive(Serialize, Debug, PartialEq)]
pub struct Owners {
    favourites: Vec<String>,
    last: String,
}

/// A change to the saved owners.
#[derive(Deserialize, Debug, Clone, Copy, PartialEq)]
#[serde(rename_all = "lowercase")]
pub enum Change {
    /// Only read.
    Read,
    /// Add a favourite.
    Add,
    /// Remove a favourite.
    Remove,
    /// Remember the last owner.
    Last,
}

/// Read an owner from typed or pasted text.
///
/// Parameters: text - name, `@name`, `owner/repo` or a GitHub address.
/// Returns: the owner, or the default one for empty text.
pub fn normalize(text: &str) -> String {
    trace!("owners::normalize: text={text}");
    let mut name = text.trim();
    name = name.strip_prefix('@').unwrap_or(name).trim();
    if let Some(start) = name.to_ascii_lowercase().rfind("github.com/") {
        name = &name[start + "github.com/".len()..];
    }
    let name = name.split('/').next().unwrap_or("").trim();
    let result = if name.is_empty() { DEFAULT } else { name }.to_owned();
    trace!("owners::normalize: result={result}");
    result
}

/// Clean a list of owners and drop repeats, ignoring case.
///
/// Parameters: owners - names in order.
/// Returns: the cleaned names in the same order.
pub fn unique<'a>(owners: impl IntoIterator<Item = &'a str>) -> Vec<String> {
    trace!("owners::unique: owners=iterator");
    let mut result: Vec<String> = Vec::new();
    for owner in owners.into_iter().map(normalize) {
        if !result.iter().any(|known| known.to_lowercase() == owner.to_lowercase()) {
            result.push(owner);
        }
    }
    trace!("owners::unique: result={result:?}");
    result
}

/// Read or change the owners in a file. Unknown keys are kept.
///
/// Parameters: path - settings file; change - what to do; owner - its subject.
/// Returns: the owners afterwards, or why they could not be saved.
fn update_file(path: &Path, change: Change, owner: &str) -> Result<Owners, String> {
    trace!("owners::update_file: path={} change={change:?} owner={owner}", path.display());
    let mut document = document(path);
    let listed = document.get("favourites").and_then(Value::as_array).cloned().unwrap_or_default();
    let mut favourites = unique(listed.iter().filter_map(Value::as_str));
    let mut last = normalize(document.get("last_owner").and_then(Value::as_str).unwrap_or(""));
    match change {
        Change::Read => {}
        Change::Add => {
            favourites.push(owner.to_owned());
            favourites = unique(favourites.iter().map(String::as_str));
        }
        Change::Remove => {
            let name = normalize(owner).to_lowercase();
            favourites.retain(|known| known.to_lowercase() != name);
        }
        Change::Last => last = normalize(owner),
    }
    if change != Change::Read {
        document.insert("favourites".into(), json!(favourites));
        if change == Change::Last {
            document.insert("last_owner".into(), json!(last));
        }
        file::replace(path, ".tmp", &document)?;
    }
    let result = Owners { favourites, last };
    trace!("owners::update_file: result={result:?}");
    Ok(result)
}

/// Read or change the saved owners.
///
/// Parameters: change - what to do; owner - its subject.
/// Returns: the owners afterwards, or why they could not be saved.
pub fn update(change: Change, owner: &str) -> Result<Owners, String> {
    trace!("owners::update: change={change:?} owner={owner}");
    let path: PathBuf = settings::folder().join("clone_owners.json");
    let result = update_file(&path, change, owner);
    trace!("owners::update: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Accept names, handles, pairs and addresses.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reads_typed_owners() {
        trace!("reads_typed_owners: parameters=none");
        for (text, expected) in [
            (" @acme ", "acme"),
            ("acme/app", "acme"),
            ("https://GitHub.com/Acme/app/", "Acme"),
            ("/", DEFAULT),
            ("", DEFAULT),
        ] {
            assert_eq!(normalize(text), expected, "{text}");
        }
        trace!("reads_typed_owners: result=()");
    }

    /// Keep unknown keys and compare names without case.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn saves_owners() {
        trace!("saves_owners: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let path = folder.path().join("new/owners.json");
        let update = |change, owner| update_file(&path, change, owner).unwrap();
        assert_eq!(update(Change::Read, ""), Owners { favourites: vec![], last: DEFAULT.into() });
        assert!(!path.exists());
        update(Change::Add, "@Acme");
        update(Change::Add, "acme");
        std::fs::write(&path, std::fs::read_to_string(&path).unwrap().replacen('{', "{\"future\": 1,", 1)).unwrap();
        assert_eq!(update(Change::Last, "other/x"), Owners { favourites: vec!["Acme".into()], last: "other".into() });
        assert_eq!(update(Change::Remove, "ACME").favourites, Vec::<String>::new());
        assert_eq!(document(&path)["future"], json!(1));
        std::fs::write(&path, "broken").unwrap();
        assert_eq!(update(Change::Read, "").last, DEFAULT);
        trace!("saves_owners: result=()");
    }
}
