//! Folder the terminals start in.

use super::{note, x11};
use crate::trace;
use std::collections::HashMap;
use std::path::PathBuf;

const SHELLS: [&str; 5] = ["bash", "zsh", "fish", "sh", "dash"];

/// Choose the starting folder.
///
/// Parameters: explicit - `--cwd` value; `~` and variables are expanded.
/// Returns: the first existing folder of the argument, `KBW_KITTY_CWD`, the
/// active window's shell and the home folder.
pub fn resolve(explicit: Option<&str>) -> PathBuf {
    trace!("resolve: explicit={explicit:?}");
    let existing = |text: &str| Some(expand(text)).filter(|path| path.is_dir());
    let folder = explicit
        .and_then(existing)
        .or_else(|| existing(&std::env::var("KBW_KITTY_CWD").ok()?))
        .or_else(|| active_shell_folder().filter(|path| path.is_dir()))
        .unwrap_or_else(|| expand("~"));
    trace!("resolve: folder={}", folder.display());
    folder
}

/// Expand variables and a leading `~`.
///
/// Parameters: text - path text; unknown variables stay as written.
/// Returns: the expanded path.
fn expand(text: &str) -> PathBuf {
    trace!("expand: text={text}");
    let mut result = String::new();
    let mut rest = text;
    while let Some(start) = rest.find('$') {
        result.push_str(&rest[..start]);
        rest = &rest[start..];
        let braced = rest[1..]
            .strip_prefix('{')
            .and_then(|tail| tail.split_once('}'));
        let (name, length) = match braced {
            Some((name, _)) => (name, name.len() + 3),
            None => {
                let end = rest[1..]
                    .find(|c: char| !c.is_ascii_alphanumeric() && c != '_')
                    .map_or(rest.len(), |end| end + 1);
                (&rest[1..end], end)
            }
        };
        match std::env::var(name) {
            Ok(value) if !name.is_empty() => result.push_str(&value),
            _ => result.push_str(&rest[..length]),
        }
        rest = &rest[length..];
    }
    result.push_str(rest);
    let path = match (result.strip_prefix('~'), std::env::home_dir()) {
        (Some(""), Some(home)) => home,
        (Some(tail), Some(home)) if tail.starts_with('/') => {
            home.join(tail.trim_start_matches('/'))
        }
        _ => PathBuf::from(result),
    };
    trace!("expand: path={}", path.display());
    path
}

/// Read the folder of the shell inside the focused X11 window.
///
/// Parameters: none.
/// Returns: its working folder, or None without X11, a window or access.
fn active_shell_folder() -> Option<PathBuf> {
    trace!("active_shell_folder: parameters=none");
    let window_pid = x11::Desktop::connect()?.active_window_pid()?;
    let pid = newest_shell(window_pid).unwrap_or(window_pid);
    let folder = std::fs::read_link(format!("/proc/{pid}/cwd")).ok();
    note!("active window pid={window_pid}, shell pid={pid}, folder={folder:?}");
    folder
}

/// Find the most recent shell started below a process.
///
/// Parameters: root - ancestor process ID.
/// Returns: the highest descendant shell process ID, or None without one.
fn newest_shell(root: u32) -> Option<u32> {
    trace!("newest_shell: root={root}");
    let mut children: HashMap<u32, Vec<(u32, bool)>> = HashMap::new();
    for entry in std::fs::read_dir("/proc").ok()?.flatten() {
        let Some(pid) = entry
            .file_name()
            .to_str()
            .and_then(|name| name.parse().ok())
        else {
            continue;
        };
        let Ok(stat) = std::fs::read(entry.path().join("stat")) else {
            continue;
        };
        if let Some((name, parent)) = parse_stat(&String::from_utf8_lossy(&stat)) {
            let is_shell = SHELLS.contains(&name.as_str());
            children.entry(parent).or_default().push((pid, is_shell));
        }
    }
    let mut newest = None;
    let mut queue = vec![root];
    while let Some(pid) = queue.pop() {
        for (child, is_shell) in children.remove(&pid).unwrap_or_default() {
            queue.push(child);
            if is_shell {
                newest = newest.max(Some(child));
            }
        }
    }
    trace!("newest_shell: newest={newest:?}");
    newest
}

/// Read the name and parent from `/proc/<pid>/stat`.
///
/// Parameters: stat - file content; the name may contain spaces and brackets.
/// Returns: the process name and parent ID, or None for malformed content.
fn parse_stat(stat: &str) -> Option<(String, u32)> {
    let (_, tail) = stat.split_once('(')?;
    let (name, fields) = tail.rsplit_once(')')?;
    let parent = fields.split_whitespace().nth(1)?.parse().ok()?;
    trace!("parse_stat: name={name}, parent={parent}");
    Some((name.to_owned(), parent))
}
