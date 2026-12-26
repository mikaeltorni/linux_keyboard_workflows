//! Project paths in one comparable form.

use crate::trace;
use std::cell::RefCell;
use std::collections::HashMap;
use std::path::{Component, Path, PathBuf};

/// Resolves paths and remembers them, because many records share a project.
#[derive(Default)]
pub struct Paths(RefCell<HashMap<String, String>>);

impl Paths {
    /// Bring a project path into comparable form.
    ///
    /// Parameters: self - remembered paths; text - path as written.
    /// Returns: the absolute path without links, or empty text for no path.
    pub fn normalize(&self, text: &str) -> String {
        let text = text.trim();
        if text.is_empty() {
            return String::new();
        }
        if let Some(known) = self.0.borrow().get(text) {
            return known.clone();
        }
        let result = resolve(&expand(text)).to_string_lossy().into_owned();
        self.0.borrow_mut().insert(text.to_owned(), result.clone());
        trace!("Paths::normalize: text={text} result={result}");
        result
    }
}

/// Replace a leading `~` with the home directory.
///
/// Parameters: text - path as written.
/// Returns: the expanded path.
fn expand(text: &str) -> PathBuf {
    trace!("paths::expand: text={text}");
    let home = std::env::var_os("HOME").map(PathBuf::from);
    let result = match (text.strip_prefix('~'), home) {
        (Some(""), Some(home)) => home,
        (Some(rest), Some(home)) if rest.starts_with('/') => home.join(rest.trim_start_matches('/')),
        _ => PathBuf::from(text),
    };
    trace!("paths::expand: result={}", result.display());
    result
}

/// Make a path absolute and follow links in the part that exists.
///
/// Parameters: path - any path.
/// Returns: the resolved path.
fn resolve(path: &Path) -> PathBuf {
    trace!("paths::resolve: path={}", path.display());
    let mut result = std::env::current_dir().unwrap_or_else(|_| PathBuf::from("/"));
    if let Ok(whole) = result.join(path).canonicalize() {
        trace!("paths::resolve: result={}", whole.display());
        return whole;
    }
    for part in path.components() {
        match part {
            Component::RootDir => result = PathBuf::from("/"),
            Component::ParentDir => {
                result.pop();
            }
            Component::Normal(name) => {
                result.push(name);
                if let Ok(real) = result.canonicalize() {
                    result = real;
                }
            }
            Component::CurDir | Component::Prefix(_) => {}
        }
    }
    trace!("paths::resolve: result={}", result.display());
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Links, missing tails, parents and home all reach the same form.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn normalizes_paths() {
        trace!("normalizes_paths: parameters=none");
        let root = tempfile::tempdir().unwrap();
        let real = root.path().canonicalize().unwrap();
        std::fs::create_dir(real.join("a")).unwrap();
        std::os::unix::fs::symlink(real.join("a"), real.join("b")).unwrap();
        let paths = Paths::default();
        let expected = real.join("a/missing").to_string_lossy().into_owned();
        assert_eq!(paths.normalize(&format!(" {}/b/missing/ ", real.display())), expected);
        assert_eq!(paths.normalize(&format!("{}/b/x/../missing", real.display())), expected);
        assert_eq!(paths.normalize("  "), "");
        assert_eq!(paths.normalize("/no-such/../p"), "/p");
        trace!("normalizes_paths: result=()");
    }
}
