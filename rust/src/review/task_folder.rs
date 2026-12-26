//! Finds the checkout that a running agent works in.
use super::sessions::field;
use super::{decode_path, encode_path, position, range};
use crate::notes::title;
use crate::trace;
use regex::Regex;
use serde::Serialize;
use serde_json::Value;
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Seek, SeekFrom};
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::sync::{LazyLock, Mutex};
use std::time::Duration;

/// Longest wait for the list of worktrees.
const GIT_LIMIT: Duration = Duration::from_secs(5);
/// Tool names whose records hold the folder of a command.
const COMMAND_TOOLS: [&str; 3] = ["exec", "exec_command", "functions.exec"];

static SESSION_ID: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b").expect("the pattern is valid")
});
static WORKDIR: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(r#"["']workdir["']\s*:\s*"((?:\\.|[^"\\])*)""#).expect("the pattern is valid")
});
/// Worktrees already found, by main checkout and folder name.
static NAMED: LazyLock<Mutex<HashMap<(PathBuf, String), PathBuf>>> = LazyLock::new(Mutex::default);
/// Session logs already read, by Codex folder and session.
static LOGS: LazyLock<Mutex<HashMap<(PathBuf, String), Log>>> = LazyLock::new(Mutex::default);

/// The read part of one session log.
#[derive(Clone, Debug)]
struct Log {
    path: PathBuf,
    /// End of the last complete line.
    offset: u64,
    /// Checkouts in order of use.
    checkouts: Vec<PathBuf>,
}

/// The checkout of one agent.
#[derive(Debug, PartialEq, Serialize)]
pub struct Found {
    /// Folder, with one character per byte.
    path: String,
    /// What named the folder: its title, its session log, or nothing.
    source: &'static str,
}

/// Replace a leading `~` with the home folder.
///
/// Parameters: text - marked path text.
/// Returns: the path.
fn expand(text: &str) -> PathBuf {
    trace!("task_folder::expand: text={text:?}");
    let path = decode_path(&position::to_wire(text));
    let result = match (path.strip_prefix("~"), std::env::var_os("HOME")) {
        (Ok(rest), Some(home)) => Path::new(&home).join(rest),
        _ => path,
    };
    trace!("task_folder::expand: result={}", result.display());
    result
}

/// Follow links in the part of a path that exists.
///
/// Parameters: path - any path.
/// Returns: the full path.
fn resolve(path: &Path) -> PathBuf {
    trace!("task_folder::resolve: path={}", path.display());
    let result = path.canonicalize().unwrap_or_else(|_| match (path.parent(), path.file_name()) {
        (Some(parent), Some(name)) if parent != Path::new("") => resolve(parent).join(name),
        _ => std::path::absolute(path).unwrap_or_else(|_| path.to_owned()),
    });
    trace!("task_folder::resolve: result={}", result.display());
    result
}

/// Find the checkout that contains a path.
///
/// Parameters: path - file or folder, which may be missing.
/// Returns: the nearest checkout, if any.
fn checkout_root(path: &Path) -> Option<PathBuf> {
    trace!("task_folder::checkout_root: path={}", path.display());
    let start = if path.is_dir() { path } else { path.parent().unwrap_or(path) };
    let result = start.ancestors().find(|folder| folder.join(".git").exists()).map(|folder| {
        resolve(if folder == Path::new("") { Path::new(".") } else { folder })
    });
    trace!("task_folder::checkout_root: result={result:?}");
    result
}

/// Find a registered worktree by its folder name.
///
/// Parameters: root - any checkout; name - folder name from the window title.
/// Returns: the worktree, if it exists.
fn named(root: &Path, name: &str) -> Option<PathBuf> {
    trace!("task_folder::named: root={} name={name:?}", root.display());
    let key = (root.to_owned(), name.to_owned());
    let known = NAMED.lock().unwrap_or_else(|error| error.into_inner()).get(&key).cloned();
    let result = known.filter(|path| path.join(".git").is_file()).or_else(|| {
        let worktrees = range::worktrees(&range::Checkout::new(root, GIT_LIMIT)).unwrap_or_default();
        worktrees.iter().map(range::Worktree::folder).find(|path| {
            path.file_name().is_some_and(|last| last == name) && path.join(".git").is_file()
        })
    });
    if let Some(path) = &result {
        NAMED.lock().unwrap_or_else(|error| error.into_inner()).insert(key, path.clone());
    }
    trace!("task_folder::named: result={result:?}");
    result
}

/// Read JSON that may name files that are not UTF-8.
///
/// Parameters: raw - JSON text.
/// Returns: the value with such bytes marked, or nothing when it is not JSON.
fn decode(raw: &str) -> Option<Value> {
    // Called for every command in a session log, so it does not print.
    serde_json::from_str(&position::mark_bytes(raw)).ok()
}

/// Read the folder from one command record. Other text in the log is ignored.
///
/// Parameters: line - one log line.
/// Returns: the folder, if the line is a command with one.
fn command_folder(line: &[u8]) -> Option<PathBuf> {
    // Called for every line of a session log, so it does not print.
    // Most lines are long messages, so skip them before reading the JSON.
    if !line.windows(7).any(|part| part == b"workdir") {
        return None;
    }
    let record = decode(std::str::from_utf8(line).ok()?)?;
    let payload = record.get("payload")?;
    if !COMMAND_TOOLS.contains(&payload.get("name")?.as_str()?) {
        return None;
    }
    let present = |name: &str| payload.get(name).filter(|value| !value.is_null());
    let folder = |value: &Value| Some(expand(&field(value, "workdir"))).filter(|path| path != Path::new(""));
    match present("input").or_else(|| present("arguments"))? {
        input @ Value::Object(_) => folder(input),
        Value::String(text) => {
            decode(text).as_ref().and_then(folder).or_else(|| {
                let quoted = format!("\"{}\"", WORKDIR.captures(text)?.get(1)?.as_str());
                let name = decode(&quoted)?;
                name.as_str().filter(|name| !name.is_empty()).map(expand)
            })
        }
        _ => None,
    }
}

/// Read the lines added to a log. An unfinished line waits for the next read.
///
/// Parameters: log - log to update.
/// Returns: unit, or why the file could not be read.
fn read_new(log: &mut Log) -> std::io::Result<()> {
    trace!("task_folder::read_new: log={log:?}");
    let mut file = File::open(&log.path)?;
    if file.metadata()?.len() < log.offset {
        log.offset = 0;
        log.checkouts.clear();
    }
    file.seek(SeekFrom::Start(log.offset))?;
    let mut reader = BufReader::with_capacity(1 << 16, file);
    let mut line = Vec::new();
    loop {
        line.clear();
        let size = reader.read_until(b'\n', &mut line)?;
        if !line.ends_with(b"\n") {
            break;
        }
        log.offset += size as u64;
        let checkout = command_folder(&line)
            .and_then(|folder| checkout_root(&folder))
            .filter(|folder| folder.join(".git").is_file());
        if let Some(checkout) = checkout {
            if log.checkouts.last() != Some(&checkout) {
                log.checkouts.push(checkout);
            }
        }
    }
    trace!("task_folder::read_new: result=()");
    Ok(())
}

/// Find the newest log of a session.
///
/// Parameters: folder - folder to search; ending - end of the file name.
/// Returns: the time and path of the newest match.
fn newest(folder: &Path, ending: &[u8]) -> Option<(std::time::SystemTime, PathBuf)> {
    // Called for every folder of old sessions, so it does not print.
    std::fs::read_dir(folder)
        .ok()?
        .flatten()
        .filter_map(|entry| {
            if entry.file_type().ok()?.is_dir() {
                newest(&entry.path(), ending)
            } else if entry.file_name().as_bytes().ends_with(ending) {
                Some((std::fs::metadata(entry.path()).ok()?.modified().ok()?, entry.path()))
            } else {
                None
            }
        })
        .max()
}

/// Read the checkouts that a session used.
///
/// Parameters: home - Codex folder; session - session identifier.
/// Returns: the checkouts in order of use, or nothing without a log.
fn used(home: PathBuf, session: &str) -> Option<Vec<PathBuf>> {
    trace!("task_folder::used: home={} session={session}", home.display());
    let key = (home, session.to_owned());
    let known = LOGS.lock().unwrap_or_else(|error| error.into_inner()).get(&key).cloned();
    let mut log = match known.filter(|log| log.path.is_file()) {
        Some(log) => log,
        None => {
            let ending = format!("{session}.jsonl");
            let (_, path) = newest(&key.0.join("sessions"), ending.as_bytes())?;
            Log { path, offset: 0, checkouts: Vec::new() }
        }
    };
    // A log that cannot be read now keeps what was read before.
    let _ = read_new(&mut log);
    let result = log.checkouts.clone();
    LOGS.lock().unwrap_or_else(|error| error.into_inner()).insert(key, log);
    trace!("task_folder::used: result={result:?}");
    Some(result)
}

/// Find the checkout of one agent.
///
/// Parameters: agent - tracker row with its window title and session.
/// Returns: the task's folder, or the folder the agent started in.
pub fn find(agent: &Value) -> Found {
    trace!("task_folder::find: agent=private");
    let start = [field(agent, "project_path"), field(agent, "cwd"), ".".into()];
    let start = resolve(&expand(start.iter().find(|text| !text.is_empty()).expect("the last is set")));
    let name = title::split(field(agent, "review_window_title").trim()).map(|title| title.worktree);
    let found = |path: &Path, source| Found { path: encode_path(path.as_os_str().as_bytes()), source };
    let mut result = found(&start, "");
    if let Some(root) = checkout_root(&start) {
        let titled = name.as_deref().filter(|name| *name != title::MAIN_CHECKOUT);
        if let Some(path) = titled.and_then(|name| self::named(&root, name)) {
            result = found(&path, "title");
        } else if field(agent, "kind").trim() == "codex" {
            result = found(&root, "");
            let session = ["runtime_session_id", "active_turn_id", "task_description", "command"]
                .iter()
                .find_map(|key| SESSION_ID.find_iter(&field(agent, key)).last().map(|id| id.as_str().to_owned()));
            let home = Some(field(agent, "codex_home")).filter(|text| !text.is_empty());
            let home = expand(home.as_deref().unwrap_or("~/.codex"));
            if let Some(checkouts) = session.and_then(|session| used(home, &session)) {
                let latest = checkouts.iter().rev().find(|path| {
                    path.join(".git").is_file()
                        && name.as_ref().is_none_or(|name| path.file_name().is_some_and(|last| last == name.as_str()))
                });
                result = found(latest.unwrap_or(&root), "log");
            }
        }
    }
    trace!("task_folder::find: result={result:?}");
    result
}
