//! Finds the commits that belong to a task.
use super::{decode_path, encode_path, git};
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// A checkout to inspect.
#[derive(Debug, Deserialize)]
pub struct Checkout {
    /// Folder, with one character per byte.
    path: String,
    /// Longest wait for each Git command, in seconds.
    timeout: f64,
}

impl Checkout {
    /// Describe a checkout.
    ///
    /// Parameters: root - folder; limit - longest wait for each Git command.
    /// Returns: the request.
    pub fn new(root: &Path, limit: Duration) -> Self {
        trace!("Checkout::new: root={} limit={limit:?}", root.display());
        let result = Self {
            path: encode_path(root.as_os_str().as_bytes()),
            timeout: limit.as_secs_f64(),
        };
        trace!("Checkout::new: result={result:?}");
        result
    }
}

/// A checkout and its branch.
#[derive(Debug, Serialize)]
pub struct Worktree {
    /// Folder, with one character per byte.
    path: String,
    branch: String,
}

impl Worktree {
    /// Read the folder.
    ///
    /// Parameters: self - worktree.
    /// Returns: its path.
    pub fn folder(&self) -> PathBuf {
        trace!("Worktree::folder: self={self:?}");
        let result = decode_path(&self.path);
        trace!("Worktree::folder: result={}", result.display());
        result
    }
}

/// A task whose first commit is wanted.
#[derive(Debug, Deserialize)]
pub struct Task {
    #[serde(flatten)]
    checkout: Checkout,
    branch: String,
    /// Main branch, unless the checkout is the main one.
    primary: Option<String>,
}

/// A task tip that may be on a remote branch.
#[derive(Debug, Deserialize)]
pub struct Tip {
    #[serde(flatten)]
    checkout: Checkout,
    /// Task branch when a published range is wanted, otherwise the main branch.
    branch: String,
    head: String,
    /// Remote branch that contains the tip.
    #[serde(default)]
    published: String,
}

/// Commits after `base` up to `tip`.
#[derive(Debug, Serialize)]
pub struct Range {
    base: String,
    tip: String,
}

/// Git in one checkout.
struct Repository {
    root: PathBuf,
    limit: Duration,
}

impl Repository {
    /// Open a checkout.
    ///
    /// Parameters: checkout - folder and time limit.
    /// Returns: the repository.
    fn new(checkout: &Checkout) -> Self {
        trace!("Repository::new: checkout={checkout:?}");
        let result = Self {
            root: decode_path(&checkout.path),
            limit: Duration::from_secs_f64(checkout.timeout),
        };
        trace!("Repository::new: result={}", result.root.display());
        result
    }

    /// Read one line.
    ///
    /// Parameters: self - repository; arguments - Git operands.
    /// Returns: the line, or what Git reported.
    fn word(&self, arguments: &[&str]) -> Result<String, String> {
        trace!("Repository::word: root={} arguments={arguments:?}", self.root.display());
        let result = git::word(&self.root, arguments, self.limit);
        trace!("Repository::word: result={result:?}");
        result
    }

    /// Read lines.
    ///
    /// Parameters: self - repository; arguments - Git operands.
    /// Returns: the lines, or what Git reported.
    fn lines(&self, arguments: &[&str]) -> Result<Vec<String>, String> {
        trace!("Repository::lines: root={} arguments={arguments:?}", self.root.display());
        let output = git::run(&self.root, arguments, self.limit)?;
        let result: Vec<String> = String::from_utf8_lossy(&output).lines().map(str::to_owned).collect();
        trace!("Repository::lines: result={} lines", result.len());
        Ok(result)
    }

    /// List merges, newest first.
    ///
    /// Parameters: self - repository; arguments - which merges to list.
    /// Returns: each merge followed by its parents, or what Git reported.
    fn merges(&self, arguments: &[&str]) -> Result<Vec<Vec<String>>, String> {
        trace!("Repository::merges: arguments={arguments:?}");
        let operands = [&["rev-list", "--merges", "--parents"], arguments].concat();
        let lines = self.lines(&operands)?;
        let result: Vec<Vec<String>> =
            lines.iter().map(|line| line.split_whitespace().map(str::to_owned).collect()).collect();
        trace!("Repository::merges: result={} merges", result.len());
        Ok(result)
    }
}

/// List every checkout of a repository, the main one first.
///
/// Parameters: request - any checkout.
/// Returns: folders with their branches, or what failed.
pub fn worktrees(request: &Checkout) -> Result<Vec<Worktree>, String> {
    trace!("range::worktrees: request={request:?}");
    let repository = Repository::new(request);
    let output = git::run(&repository.root, &["worktree", "list", "--porcelain", "-z"], repository.limit)?;
    let mut result: Vec<Worktree> = Vec::new();
    for field in output.split(|byte| *byte == 0) {
        if let Some(path) = field.strip_prefix(b"worktree ") {
            let path = Path::new(std::ffi::OsStr::from_bytes(path));
            // A deleted checkout stays registered, so its folder may be missing.
            let path = path.canonicalize().unwrap_or_else(|_| path.to_owned());
            result.push(Worktree { path: encode_path(path.as_os_str().as_bytes()), branch: "detached".into() });
        } else if let (Some(branch), Some(entry)) = (field.strip_prefix(b"branch "), result.last_mut()) {
            let branch = String::from_utf8_lossy(branch);
            entry.branch = branch.strip_prefix("refs/heads/").unwrap_or(&branch).to_owned();
        }
    }
    trace!("range::worktrees: result={result:?}");
    Ok(result)
}

/// Find where the task started, from the latest merge of its commits.
///
/// Parameters: repository - task checkout; primary - main branch.
/// Returns: the common commit before that merge, none without a merge, or what Git reported.
fn merged_base(repository: &Repository, primary: &str) -> Result<Option<String>, String> {
    trace!("range::merged_base: primary={primary}");
    let main: HashSet<String> = repository.lines(&["rev-list", "--first-parent", primary])?.into_iter().collect();
    let mut task: HashSet<String> = repository.lines(&["rev-list", "--first-parent", "HEAD"])?.into_iter().collect();
    task.retain(|commit| !main.contains(commit));
    let merges = repository.merges(&["--first-parent", primary])?;
    // Git lists the newest first, so the last match is the first merge of the task.
    let first = merges.iter().rev().find_map(|line| {
        let merged = line.iter().skip(2).find(|parent| task.contains(*parent))?;
        Some((&line[1], merged))
    });
    let result = match first {
        Some((before, merged)) => Some(repository.word(&["merge-base", before, merged])?),
        None => None,
    };
    trace!("range::merged_base: result={result:?}");
    Ok(result)
}

/// Find the commit before the changes that still need a review.
///
/// Parameters: request - task checkout.
/// Returns: the commit, or what Git reported.
pub fn start(request: &Task) -> Result<String, String> {
    trace!("range::start: request={request:?}");
    let repository = Repository::new(&request.checkout);
    let head = repository.word(&["rev-parse", "HEAD"])?;
    let result = if let Some(primary) = &request.primary {
        if let Some(base) = merged_base(&repository, primary)? {
            base
        } else {
            let common = repository.word(&["merge-base", primary, "HEAD"])?;
            let merge = if common == head {
                repository.merges(&[primary])?.into_iter().find(|line| line.iter().skip(2).any(|parent| *parent == head))
            } else {
                None
            };
            merge.map_or(common, |line| line[1].clone())
        }
    } else {
        repository.word(&["rev-parse", "@{upstream}"]).unwrap_or(head)
    };
    trace!("range::start: task={} result={result}", request.branch);
    Ok(result)
}

/// Find the remote copy of the main branch that contains a task.
///
/// Parameters: request - task tip and main branch.
/// Returns: the remote branch, empty when none or several match, or what Git reported.
pub fn published_ref(request: &Tip) -> Result<String, String> {
    trace!("range::published_ref: request={request:?}");
    let repository = Repository::new(&request.checkout);
    let local = format!("refs/heads/{}", request.branch);
    let upstream = repository.word(&["for-each-ref", "--format=%(upstream)", &local])?;
    let mut found =
        repository.lines(&["for-each-ref", "--format=%(refname)", "--contains", &request.head, "refs/remotes"])?;
    if upstream.is_empty() {
        found.retain(|name| name.splitn(4, '/').last() == Some(request.branch.as_str()));
    } else {
        found.retain(|name| *name == upstream);
    }
    let result = if found.len() == 1 { found.remove(0) } else { String::new() };
    trace!("range::published_ref: result={result}");
    Ok(result)
}

/// Find where a task started when the main branch moved forward to it without a merge.
///
/// Parameters: repository - task checkout; request - task tip and remote branch.
/// Returns: the start if the branch log accounts for every commit, or what Git reported.
fn forwarded_base(repository: &Repository, request: &Tip) -> Result<Option<String>, String> {
    trace!("range::forwarded_base: request={request:?}");
    let mut result = None;
    if !request.branch.starts_with("detached@") {
        let branch = format!("refs/heads/{}", request.branch);
        let log = repository.lines(&["reflog", "show", "--format=%H %gs", &branch])?;
        if let Some((created, moves)) = log.split_last() {
            let commit = |line: &str| line.split(' ').next().unwrap_or_default().to_owned();
            let only_commits = !moves.is_empty() && moves.iter().all(|line| line.contains(" commit: "));
            if only_commits && created.contains(" branch: Created from ") {
                let base = commit(created);
                let history =
                    repository.lines(&["rev-list", "--first-parent", &format!("{base}..{}", request.published)])?;
                let recorded = moves.iter().map(|line| commit(line));
                let shared = history.iter().skip_while(|item| **item != request.head).cloned();
                if history.contains(&request.head) && recorded.eq(shared) {
                    result = Some(base);
                }
            }
        }
    }
    trace!("range::forwarded_base: result={result:?}");
    Ok(result)
}

/// Find the commits with which a task was published.
///
/// Parameters: request - task tip, its branch and the remote branch.
/// Returns: the range, none when it cannot be proven, or what Git reported.
pub fn published(request: &Tip) -> Result<Option<Range>, String> {
    trace!("range::published: request={request:?}");
    let repository = Repository::new(&request.checkout);
    let span = format!("{}..{}", request.head, request.published);
    let merges = repository.merges(&["--first-parent", "--ancestry-path", &span])?;
    let result = match merges.into_iter().find(|line| line.len() == 3 && line[2] == request.head) {
        Some(line) => Some(Range { base: line[1].clone(), tip: line[0].clone() }),
        None => forwarded_base(&repository, request)?.map(|base| Range { base, tip: request.head.clone() }),
    };
    trace!("range::published: result={result:?}");
    Ok(result)
}

/// A task's own commits, whether or not they were pushed.
#[derive(Debug, Serialize)]
pub struct Local {
    /// Main checkout, with one character per byte.
    primary: String,
    branch: String,
    pub base: String,
    head: String,
    count: usize,
}

/// Find the commits made in a linked worktree since its branch was created.
///
/// Parameters: request - worktree.
/// Returns: the commits, or nothing when there are none or the start is unknown.
pub fn local(request: &Checkout) -> Option<Local> {
    trace!("range::local: request={request:?}");
    let repository = Repository::new(request);
    let git = |arguments: &[&str]| repository.word(arguments).ok().filter(|line| !line.is_empty());
    let result = (|| {
        if !repository.root.join(".git").is_file() {
            return None;
        }
        let output = git::run(&repository.root, &["worktree", "list", "--porcelain", "-z"], repository.limit).ok()?;
        let primary = output.split(|byte| *byte == 0).next()?.strip_prefix(b"worktree ")?;
        let branch = git(&["branch", "--show-current"])?;
        let head = git(&["rev-parse", "--verify", "HEAD^{commit}"])?;
        let log = repository.lines(&["reflog", "show", "--format=%H%x09%gs", &format!("refs/heads/{branch}")]).ok()?;
        let (base, action) = log.last()?.split_once('\t')?;
        if primary == repository.root.as_os_str().as_bytes()
            || !action.starts_with("branch: Created from ")
            || git(&["merge-base", base, &head])? != base
        {
            return None;
        }
        let count = git(&["rev-list", "--count", &format!("{base}..{head}")])?.parse().ok().filter(|count| *count > 0)?;
        Some(Local { primary: encode_path(primary), branch, base: base.to_owned(), head: head.clone(), count })
    })();
    trace!("range::local: result={result:?}");
    result
}
