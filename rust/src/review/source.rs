//! Collects numbered source text for code questions, without private files and passwords.
use super::range::{self, Checkout};
use super::{decode_path, git};
use crate::notes::title::is_printable;
use crate::trace;
use caseless::default_case_fold_str;
use regex::Regex;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeSet, HashMap, HashSet};
use std::fs::File;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use std::sync::LazyLock;
use std::time::Duration;

/// Longest wait for each Git command.
const LIMIT: Duration = Duration::from_secs(15);
/// Most characters of source text in one answer.
const TEXT_LIMIT: usize = 70_000;
/// Most characters of one nearby file.
const FILE_LIMIT: usize = 24_000;
/// Most characters of one patch.
const PATCH_LIMIT: usize = 12_000;
/// Most characters of all patches.
const DELTA_LIMIT: usize = 30_000;
/// Files with a private key are left out completely.
const KEY_MARK: &str = "PRIVATE KEY-----";
const REDACTED: &str = "[redacted]";

/// Names of files that must never be sent.
static PRIVATE: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"(?i)(^|/)(\.git|\.env[^/]*|\.ssh|\.aws|\.gnupg|\.npmrc|\.netrc|\.pypirc|\.venv|",
        r"\.log|node_modules|__pycache__|id_(rsa|ed25519|ecdsa).*|",
        r"(?:.*[._-])?(?:secrets?|credentials?|tokens?|sessions?|transcripts?|rollout|auth)",
        r"(?:[._-].*)?\.(?:json|txt|env|ini|toml|ya?ml|csv|db|sqlite)",
        r"|(?:used_)?notes\.(?:json|txt)|.*\.(?:pem|p12|pfx|key|keystore|log|jsonl))(/|$)",
    ))
    .expect("the pattern is valid")
});
/// Lines that probably contain a password.
static SECRET: LazyLock<Regex> = LazyLock::new(|| {
    Regex::new(concat!(
        r"(?i)-----BEGIN [\w ]*PRIVATE KEY|\b(?:sk-(?:or-v1-)?|gh[pousr]_|github_pat_)[\w-]{15,}",
        r#"|(?:password|passwd|secret|token|api[_-]?key|authorization)["']?\s*[:=]\s*["']?[^\s]{6,}"#,
    ))
    .expect("the pattern is valid")
});
/// First new line of a patch.
static HUNK: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"(?m)^@@ .*?\+(\d+)").expect("the pattern is valid"));

/// The checkout and the review shown.
#[derive(Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    root: String,
    /// Start of the review, or empty.
    base: String,
    /// Path and patch of each reviewed text file.
    reviewed: Vec<(String, String)>,
    /// File shown now, or empty.
    selected: String,
}

/// Source text of a checkout.
#[derive(Serialize)]
pub struct Context {
    /// Every file that may be read.
    files: Vec<String>,
    delta: String,
    /// Changed files and their neighbours, with numbered text.
    nearby: Vec<(String, String)>,
}

/// Files or text to look up.
#[derive(Deserialize)]
pub struct Lookup {
    /// Checkout, with one character per byte.
    root: String,
    /// Files that may be read.
    files: Vec<String>,
    /// Text to find. Without it, the files are read.
    find: Option<String>,
}

/// Decide whether a file may be read.
///
/// Parameters: name - path in the checkout.
/// Returns: whether it is not private.
fn is_allowed(name: &str) -> bool {
    // Called for every file of a checkout, so it does not print.
    !name.is_empty() && name.chars().all(|letter| matches!(letter, ' '..='~') || is_printable(letter)) && !PRIVATE.is_match(name)
}

/// Split text at every line ending that Python knows.
///
/// Parameters: text - file or patch.
/// Returns: lines without endings.
fn split(text: &str) -> Vec<&str> {
    // Called for every file of a checkout, so it does not print.
    let is_end = |letter: char| matches!(letter, '\n'..='\r' | '\u{1c}'..='\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}');
    let mut result = Vec::new();
    let mut rest = text;
    while !rest.is_empty() {
        let Some((at, end)) = rest.char_indices().find(|(_, letter)| is_end(*letter)) else {
            result.push(rest);
            break;
        };
        result.push(&rest[..at]);
        let size = if rest[at..].starts_with("\r\n") { 2 } else { end.len_utf8() };
        rest = &rest[at + size..];
    }
    result
}

/// Hide a line that probably contains a password.
///
/// Parameters: line - source line.
/// Returns: the line, or a mark.
fn redact(line: &str) -> &str {
    // Called for every line, so it does not print.
    if SECRET.is_match(line) { REDACTED } else { line }
}

/// Keep the start of a text.
///
/// Parameters: text - any text; limit - most characters.
/// Returns: the start.
fn cut(text: &str, limit: usize) -> &str {
    // Called for every file, so it does not print.
    text.char_indices().nth(limit).map_or(text, |(at, _)| &text[..at])
}

/// Read a text file without following links.
///
/// Parameters: root - real path of the checkout; name - allowed file.
/// Returns: lines without passwords. Empty for links, binary files and unreadable files.
fn read(root: &Path, name: &str) -> Vec<String> {
    // Called for every file of a checkout, so it does not print.
    let is_inside = Path::new(name).components().all(|part| matches!(part, Component::Normal(_)));
    let path = root.join(name);
    if !is_inside || path.canonicalize().ok().as_ref() != Some(&path) || !path.is_file() {
        return Vec::new();
    }
    // Large binary files are recognized by their start.
    let mut start = Vec::new();
    let is_read = File::open(&path).and_then(|file| file.take(8192).read_to_end(&mut start)).is_ok();
    if !is_read || start.contains(&0) {
        return Vec::new();
    }
    let Some(text) = std::fs::read(&path).ok().and_then(|bytes| String::from_utf8(bytes).ok()) else {
        return Vec::new();
    };
    if text.contains('\0') || text.contains(KEY_MARK) {
        return Vec::new();
    }
    split(&text).into_iter().map(|line| redact(line).to_owned()).collect()
}

/// Put line numbers before lines.
///
/// Parameters: lines - source lines; rows - indexes to show.
/// Returns: numbered text.
fn number(lines: &[String], rows: impl Iterator<Item = usize>) -> String {
    // Called for every file, so it does not print.
    rows.map(|row| format!("{}:{}", row + 1, lines[row])).collect::<Vec<_>>().join("\n")
}

/// Run Git on exact names.
///
/// Parameters: root - checkout; arguments - Git operands.
/// Returns: readable output, or what Git reported.
fn query(root: &Path, arguments: &[&str]) -> Result<String, String> {
    trace!("source::query: arguments={arguments:?}");
    let operands = [&["--literal-pathspecs"], arguments].concat();
    let result = String::from_utf8_lossy(&git::run(root, &operands, LIMIT)?).into_owned();
    trace!("source::query: result={}", result.len());
    Ok(result)
}

/// List the files that may be read.
///
/// Parameters: root - checkout; arguments - Git operands for a list with NUL bytes.
/// Returns: names, or what Git reported.
fn names(root: &Path, arguments: &[&str]) -> Result<Vec<String>, String> {
    trace!("source::names: arguments={arguments:?}");
    let output = query(root, arguments)?;
    let mut seen = HashSet::new();
    let result: Vec<_> = output
        .split('\0')
        .filter(|name| is_allowed(name) && seen.insert(*name) && !root.join(name).is_symlink())
        .map(str::to_owned)
        .collect();
    trace!("source::names: result={}", result.len());
    Ok(result)
}

/// Read the patch of every file changed since a commit.
///
/// Parameters: root - checkout; base - commit.
/// Returns: file names and patches, or what Git reported.
fn patches(root: &Path, base: &str) -> Result<Vec<(String, String)>, String> {
    trace!("source::patches: base={base}");
    let options = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--no-color"];
    let listed = query(root, &[&options[..], &["--name-only", "-z", base, "--"]].concat())?;
    let listed: Vec<_> = listed.split('\0').filter(|name| !name.is_empty()).collect();
    let whole = query(root, &[&options[..], &[base, "--"]].concat())?;
    let mut starts: Vec<_> = whole.match_indices("diff --git ").map(|(at, _)| at).collect();
    starts.retain(|at| *at == 0 || whole.as_bytes()[at - 1] == b'\n');
    // Conflicts and files that became links have no single patch each. Ask for those by name.
    let is_paired = starts.len() == listed.len() && !whole.starts_with('*') && !whole.contains("\n* Unmerged path ");
    let mut result = Vec::new();
    for (index, name) in listed.iter().enumerate() {
        if !is_allowed(name) || root.join(name).is_symlink() {
            continue;
        }
        let patch = if is_paired {
            whole[starts[index]..starts.get(index + 1).copied().unwrap_or(whole.len())].to_owned()
        } else {
            query(root, &[&options[..], &[base, "--", name]].concat())?
        };
        result.push(((*name).to_owned(), patch));
    }
    trace!("source::patches: result={}", result.len());
    Ok(result)
}

/// Collect reviewed, changed and new files.
///
/// Parameters: root - checkout; request - review shown.
/// Returns: names and patches, or what Git reported.
fn changes(root: &Path, request: &Request) -> Result<Vec<(String, String)>, String> {
    trace!("source::changes: root={}", root.display());
    let mut base = request.base.clone();
    if base.is_empty() {
        base = range::local(&Checkout::new(root, LIMIT)).map_or_else(|| "HEAD".into(), |task| task.base);
    }
    let is_known = git::word(root, &["rev-parse", "--verify", "--quiet", &format!("{base}^{{commit}}")], LIMIT).is_ok();
    // Each name keeps its first place, as the shown review comes first.
    let mut order = Vec::new();
    let mut found = HashMap::new();
    let mut put = |name: String, patch: String| {
        // Called for every changed file, so it does not print.
        if patch.contains(KEY_MARK) {
            found.remove(&name);
        } else {
            order.push(name.clone());
            found.insert(name, patch);
        }
    };
    for (name, patch) in &request.reviewed {
        if is_allowed(name) {
            put(name.clone(), patch.clone());
        }
    }
    if is_known {
        for (name, patch) in patches(root, &base)? {
            put(name, patch);
        }
    }
    let mut list = vec!["ls-files", "-z", "--others", "--exclude-standard"];
    if !is_known {
        list.push("--cached");
    }
    for name in names(root, &list)? {
        put(name, "New file (all lines added)".into());
    }
    let result: Vec<_> = order.into_iter().filter_map(|name| found.remove(&name).map(|patch| (name, patch))).collect();
    trace!("source::changes: result={}", result.len());
    Ok(result)
}

/// Collect changed files first, then the files beside them.
///
/// Parameters: request - checkout and review shown.
/// Returns: the source text, or what Git reported.
pub fn context(request: &Request) -> Result<Context, String> {
    trace!("source::context: root={:?} selected={:?}", request.root, request.selected);
    let root = decode_path(&request.root);
    let files = names(&root, &["ls-files", "-z", "--cached", "--others", "--exclude-standard"])?;
    let mut changed = changes(&root, request)?;
    changed.sort_by_key(|(name, _)| *name != request.selected);
    let known: HashSet<&str> = changed.iter().map(|(name, _)| name.as_str()).collect();
    let folders: HashSet<_> = known.iter().map(|name| Path::new(name).parent()).collect();
    let beside = files.iter().filter(|name| !known.contains(name.as_str()) && folders.contains(&Path::new(name.as_str()).parent()));
    let all = changed.iter().map(|(name, patch)| (name, patch.as_str())).chain(beside.map(|name| (name, "")));
    let (mut texts, mut nearby, mut left) = (Vec::new(), Vec::new(), TEXT_LIMIT);
    for (name, patch) in all {
        if left == 0 {
            break;
        }
        if !patch.is_empty() {
            let clean = split(patch).into_iter().map(redact).collect::<Vec<_>>().join("\n");
            texts.push(format!("{name}\n{}", cut(&clean, PATCH_LIMIT)));
        }
        let lines = read(&root, name);
        if lines.is_empty() {
            continue;
        }
        let mut start = 0;
        if lines.len() > 400 {
            let line = HUNK.captures(patch).and_then(|found| found[1].parse::<usize>().ok());
            start = line.map_or(0, |line| line.saturating_sub(60)).min(lines.len());
        }
        let text = number(&lines, start..lines.len().min(start + 500));
        let text = cut(&text, left.min(FILE_LIMIT)).to_owned();
        left -= text.chars().count();
        nearby.push((name.clone(), text));
    }
    let delta = cut(&texts.join("\n"), DELTA_LIMIT).to_owned();
    trace!("source::context: files={} nearby={}", files.len(), nearby.len());
    Ok(Context { files, delta, nearby })
}

/// Read files, or find text in them.
///
/// Parameters: request - checkout, allowed files and optional text.
/// Returns: file names and numbered text.
pub fn look_up(request: &Lookup) -> Vec<(String, String)> {
    trace!("source::look_up: root={:?} files={}", request.root, request.files.len());
    let root = decode_path(&request.root);
    let mut result = Vec::new();
    let mut left = TEXT_LIMIT;
    for name in &request.files {
        let lines = read(&root, name);
        let rows: BTreeSet<usize> = match &request.find {
            None => (0..lines.len()).collect(),
            Some(wanted) => (0..lines.len())
                .filter(|row| default_case_fold_str(&lines[*row]).contains(wanted.as_str()))
                .take(8)
                .flat_map(|row| row.saturating_sub(6)..lines.len().min(row + 7))
                .collect(),
        };
        if rows.is_empty() {
            continue;
        }
        let text = cut(&number(&lines, rows.into_iter()), left).to_owned();
        left -= text.chars().count();
        result.push((name.clone(), text));
        if left == 0 {
            break;
        }
    }
    trace!("source::look_up: result={}", result.len());
    result
}

/// Read the lines of several files.
///
/// Parameters: request - checkout and allowed files.
/// Returns: the lines of each file, without passwords.
pub fn lines(request: &Lookup) -> Vec<Vec<String>> {
    trace!("source::lines: root={:?} files={}", request.root, request.files.len());
    let root: PathBuf = decode_path(&request.root);
    let result: Vec<_> = request.files.iter().map(|name| read(&root, name)).collect();
    trace!("source::lines: result={}", result.len());
    result
}
