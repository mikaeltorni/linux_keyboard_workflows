//! Shortcuts for project folders that the configuration does not name.

use super::{sequence, Binding};
use crate::notes::paths;
use crate::trace;
use std::collections::HashSet;
use std::path::{Path, PathBuf};

/// Create a shortcut for the projects folder and each project without one.
///
/// Parameters: root - projects folder; root_sequence - keys for that folder, or blank for none;
/// configured - existing shortcuts; messages - receives warnings.
/// Returns: the new shortcuts, projects ordered by name.
pub fn bindings(root: &Path, root_sequence: &str, configured: &[Binding], messages: &mut Vec<String>) -> Vec<Binding> {
    trace!("discover::bindings: root={} configured={}", root.display(), configured.len());
    if !root.exists() {
        messages.push(format!("Warning: Projects root {} does not exist. Skipping auto-generated bindings.", root.display()));
        trace!("discover::bindings: result=0");
        return Vec::new();
    }
    let mut reserved: Vec<String> = configured.iter().map(|binding| binding.sequence.clone()).collect();
    let mut known: HashSet<PathBuf> = configured
        .iter()
        .filter_map(|binding| binding.path.as_deref().filter(|path| !path.is_empty()))
        .filter_map(|path| paths::resolve(Path::new(path)).ok())
        .collect();
    let mut result = Vec::new();
    let resolved = paths::resolve(root).unwrap_or_else(|_| root.to_owned());
    if !root_sequence.is_empty() && !known.contains(&resolved) {
        if sequence::conflicts(root_sequence, &reserved) {
            messages.push(format!("Warning: Skipping root binding for {} due to sequence conflict on '{root_sequence}'.", root.display()));
        } else {
            let name = root.file_name().map(|name| name.to_string_lossy());
            result.push(Binding::folder(root_sequence, "Open projects directory", &resolved.to_string_lossy(), name.as_deref()));
            reserved.push(root_sequence.to_owned());
            known.insert(resolved);
        }
    }
    for (name, folder) in folders(root) {
        let Ok(resolved) = paths::resolve(&folder) else { continue };
        if known.contains(&resolved) {
            continue;
        }
        let Some(keys) = sequence::suggest(&name, &reserved) else {
            messages.push(format!("Warning: Could not generate unique sequence for project {name}."));
            continue;
        };
        result.push(Binding::folder(&keys, &describe(&name), &resolved.to_string_lossy(), Some(&name)));
        reserved.push(keys);
        known.insert(resolved);
    }
    trace!("discover::bindings: result={}", result.len());
    result
}

/// List the visible project folders.
///
/// Parameters: root - projects folder.
/// Returns: names and paths ordered by name without regard to case.
fn folders(root: &Path) -> Vec<(String, PathBuf)> {
    trace!("discover::folders: root={}", root.display());
    let mut result: Vec<(String, PathBuf)> = std::fs::read_dir(root)
        .into_iter()
        .flatten()
        .flatten()
        .map(|entry| (entry.file_name().to_string_lossy().into_owned(), entry.path()))
        .filter(|(name, path)| !name.starts_with('.') && path.is_dir())
        .collect();
    result.sort_by_cached_key(|(name, _)| (name.to_lowercase(), name.clone()));
    trace!("discover::folders: result={}", result.len());
    result
}

/// Describe a project's shortcut.
///
/// Parameters: name - folder name.
/// Returns: text with each word capitalized.
fn describe(name: &str) -> String {
    trace!("discover::describe: name={name}");
    let words: Vec<String> = sequence::words(name).iter().map(|word| word[..1].to_uppercase() + &word[1..]).collect();
    let result = if words.is_empty() { name.to_owned() } else { format!("Open {} project", words.join(" ")) };
    trace!("discover::describe: result={result}");
    result
}
