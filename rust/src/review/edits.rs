//! Finds and commits edits that the user saved in an editor during a review.
use super::commit::COMMIT_LIMIT;
use super::patch::{self, File};
use super::{decode_path, encode_path, git};
use crate::command;
use crate::trace;
use serde::{Deserialize, Serialize};
use std::collections::HashSet;
use std::ffi::{OsStr, OsString};
use std::io::Write;
use std::os::unix::ffi::OsStrExt;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// Longest wait for each Git command, except a commit.
const LIMIT: Duration = Duration::from_secs(60);

/// The content of a checkout at one moment.
#[derive(Debug, Serialize)]
pub struct Snapshot {
    branch: String,
    head: String,
    tree: String,
}

/// The reviewed content and the content after editing.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    root: String,
    /// Tree shown in the review.
    before: String,
    /// Tree with the saved edits.
    after: String,
    /// Commit checked out after editing.
    head: String,
    /// Edited files to commit. Empty when they are not chosen yet.
    #[serde(default)]
    paths: Vec<String>,
}

/// What changed in the editor.
#[derive(Debug, Serialize)]
pub struct Edits {
    files: Vec<File>,
    /// Changed files that are not committed yet, with one character per byte.
    paths: Vec<String>,
}

/// The content to commit.
#[derive(Debug, Serialize)]
pub struct Proposal {
    tree: String,
    /// Edits that could not be separated from earlier changes.
    combined: Vec<File>,
}

/// An approved commit.
#[derive(Debug, Deserialize)]
pub struct Approved {
    /// Checkout, with one character per byte.
    root: String,
    head: String,
    tree: String,
    subject: String,
}

/// A task whose newest commit changed.
#[derive(Debug, Deserialize)]
pub struct Task {
    /// Checkout, with one character per byte.
    root: String,
    /// Start of the review.
    base: String,
    /// Commit reviewed before editing.
    before: String,
    /// Whether the main branch is delivered from another checkout.
    is_other_checkout: bool,
}

/// The commits of a task, newest first.
#[derive(Debug, Serialize)]
pub struct Commits {
    head: String,
    base: String,
    count: usize,
    /// Short hash and subject of the newest commits.
    commits: Vec<(String, String)>,
}

/// A private Git index, so that staged files of the user stay as they are.
struct Index {
    root: PathBuf,
    folder: tempfile::TempDir,
}

impl Index {
    /// Start an index with the content of a commit or tree.
    ///
    /// Parameters: root - checkout; tree - commit or tree.
    /// Returns: the index, or why it could not be made.
    fn new(root: &Path, tree: &str) -> Result<Self, String> {
        trace!("Index::new: root={} tree={tree}", root.display());
        let folder = tempfile::tempdir().map_err(|error| error.to_string())?;
        let result = Self { root: root.to_owned(), folder };
        result.run(&["read-tree", tree], &[], LIMIT)?;
        trace!("Index::new: result={}", result.folder.path().display());
        Ok(result)
    }

    /// Run Git with this index.
    ///
    /// Parameters: self - index; arguments - Git operands; paths - exact names; limit - longest wait.
    /// Returns: standard output, or what Git reported.
    fn run(&self, arguments: &[&str], paths: &[OsString], limit: Duration) -> Result<Vec<u8>, String> {
        trace!("Index::run: arguments={arguments:?} paths={paths:?}");
        let mut index = OsString::from("GIT_INDEX_FILE=");
        index.push(self.folder.path().join("index"));
        let mut operands = vec![index, "git".into(), "--literal-pathspecs".into()];
        operands.extend(arguments.iter().map(OsString::from));
        operands.extend_from_slice(paths);
        let result = command::run("env", &self.root, &operands, limit);
        trace!("Index::run: result={:?}", result.as_ref().map(Vec::len));
        result
    }

    /// Save bytes beside the index, for Git to read.
    ///
    /// Parameters: self - index; bytes - content.
    /// Returns: the file name, or why it could not be written.
    fn file(&self, bytes: &[u8]) -> Result<OsString, String> {
        trace!("Index::file: bytes={}", bytes.len());
        let result = self.folder.path().join("input");
        std::fs::File::create(&result)
            .and_then(|mut file| file.write_all(bytes))
            .map_err(|error| error.to_string())?;
        trace!("Index::file: result={}", result.display());
        Ok(result.into())
    }

    /// Store the content of the index.
    ///
    /// Parameters: self - index.
    /// Returns: the tree, or what Git reported.
    fn tree(&self) -> Result<String, String> {
        trace!("Index::tree: self={}", self.folder.path().display());
        let output = self.run(&["write-tree"], &[], LIMIT)?;
        let result = String::from_utf8_lossy(&output).trim().to_owned();
        trace!("Index::tree: result={result}");
        Ok(result)
    }
}

/// Store the content of a checkout, except ignored files and new files in its `tmp` folder.
///
/// Parameters: root - checkout, with one character per byte.
/// Returns: the content, or what Git reported.
pub fn capture(root: &str) -> Result<Snapshot, String> {
    trace!("edits::capture: root={root:?}");
    let root = decode_path(root);
    let head = git::word(&root, &["rev-parse", "HEAD"], LIMIT)?;
    let branch = git::word(&root, &["branch", "--show-current"], LIMIT)?;
    let index = Index::new(&root, &head)?;
    index.run(&["add", "-u"], &[], LIMIT)?;
    // Leaving out `tmp` here avoids reading large build folders.
    let list = ["ls-files", "-z", "--others", "--exclude-standard", "--exclude=/tmp/"];
    let added = index.run(&list, &[], LIMIT)?;
    if !added.is_empty() {
        let mut names = OsString::from("--pathspec-from-file=");
        names.push(index.file(&added)?);
        index.run(&["add", "--pathspec-file-nul"], &[names], LIMIT)?;
    }
    let result = Snapshot { branch, head, tree: index.tree()? };
    trace!("edits::capture: result={result:?}");
    Ok(result)
}

/// List the files that differ. A renamed file counts as two.
///
/// Parameters: root - checkout; start, end - trees or commits.
/// Returns: names, or what Git reported.
fn changed(root: &Path, start: &str, end: &str) -> Result<Vec<Vec<u8>>, String> {
    trace!("edits::changed: root={} start={start} end={end}", root.display());
    let output = git::run(root, &["diff", "--no-renames", "--name-only", "-z", start, end, "--"], LIMIT)?;
    let result = git::names(&output);
    trace!("edits::changed: result={}", result.len());
    Ok(result)
}

/// Read the differences between two trees.
///
/// Parameters: root - checkout; start, end - trees.
/// Returns: changed files, or what Git reported.
fn between(root: &Path, start: &str, end: &str) -> Result<Vec<File>, String> {
    trace!("edits::between: root={} start={start} end={end}", root.display());
    let operands = ["diff", "--no-ext-diff", "--no-color", "--no-renames", start, end, "--"];
    let output = git::run(root, &operands, LIMIT)?;
    let result = patch::parse(&String::from_utf8_lossy(&output));
    trace!("edits::between: result={}", result.len());
    Ok(result)
}

/// Find what changed in the editor.
///
/// Parameters: request - content before and after editing.
/// Returns: the changes, or what Git reported.
pub fn find(request: &Request) -> Result<Edits, String> {
    trace!("edits::find: request={request:?}");
    let root = decode_path(&request.root);
    let files = between(&root, &request.before, &request.after)?;
    // The user may already have committed some of the edits.
    let pending: HashSet<_> = changed(&root, &request.head, &request.after)?.into_iter().collect();
    let paths = changed(&root, &request.before, &request.after)?;
    let paths = paths.iter().filter(|path| pending.contains(*path)).map(|path| encode_path(path)).collect();
    let result = Edits { files, paths };
    trace!("edits::find: result={}", result.files.len());
    Ok(result)
}

/// Build the content to commit, without earlier uncommitted changes where possible.
///
/// Parameters: request - content before and after editing, and the files to commit.
/// Returns: the content, or what Git reported.
pub fn propose(request: &Request) -> Result<Proposal, String> {
    trace!("edits::propose: request={request:?}");
    let root = decode_path(&request.root);
    let paths: Vec<OsString> = request.paths.iter().map(|path| decode_path(path).into()).collect();
    let index = Index::new(&root, &request.head)?;
    let operands = ["diff", "--binary", "--no-renames", "--no-ext-diff", "--no-color", &request.before, &request.after, "--"];
    let patch = index.run(&operands, &paths, LIMIT)?;
    let patch = index.file(&patch)?;
    let mut combined = Vec::new();
    if index.run(&["apply", "--cached", "--3way"], &[patch], LIMIT).is_err() {
        // The edits touch earlier uncommitted lines. The user must review both together.
        index.run(&["read-tree", "--reset", &request.head], &[], LIMIT)?;
        index.run(&["restore", "--staged", "--source", &request.after, "--"], &paths, LIMIT)?;
        combined = between(&root, &request.head, &index.tree()?)?;
    }
    let result = Proposal { tree: index.tree()?, combined };
    trace!("edits::propose: result={}", result.tree);
    Ok(result)
}

/// Commit the approved content and keep other staged files staged.
///
/// Parameters: approved - content and subject.
/// Returns: unit, or why nothing was committed.
pub fn commit(approved: &Approved) -> Result<(), String> {
    trace!("edits::commit: approved={approved:?}");
    let root = decode_path(&approved.root);
    let names = changed(&root, &approved.head, &approved.tree)?;
    let paths: Vec<&OsStr> = names.iter().map(|name| OsStr::from_bytes(name)).collect();
    if !paths.is_empty() {
        let list = |arguments: &[&str]| -> Result<HashSet<Vec<u8>>, String> {
            // Called for each comparison, so it does not print.
            let mut operands: Vec<&OsStr> = ["--literal-pathspecs", "diff", "--cached", "--no-renames", "--name-only", "-z"]
                .iter()
                .chain(arguments)
                .map(OsStr::new)
                .collect();
            operands.push(OsStr::new("--"));
            operands.extend(&paths);
            Ok(git::names(&git::run(&root, &operands, LIMIT)?).into_iter().collect())
        };
        if !list(&[])?.is_disjoint(&list(&[&approved.tree])?) {
            return Err("Unstage the edited files before retrying. Other staged files can stay.".into());
        }
    }
    let index = Index::new(&root, &approved.tree)?;
    index.run(&["commit", "-m", &approved.subject], &[], COMMIT_LIMIT)?;
    let mut operands: Vec<&OsStr> = ["--literal-pathspecs", "reset", "-q", "HEAD", "--"].map(OsStr::new).to_vec();
    operands.extend(&paths);
    git::run(&root, &operands, LIMIT)?;
    trace!("edits::commit: result=()");
    Ok(())
}

/// List the commits of a task after an edit was committed.
///
/// Parameters: task - checkout and reviewed range.
/// Returns: the new range, or what Git reported.
pub fn commits(task: &Task) -> Result<Commits, String> {
    trace!("edits::commits: task={task:?}");
    let root = decode_path(&task.root);
    let head = git::word(&root, &["rev-parse", "HEAD"], LIMIT)?;
    let base = if task.is_other_checkout {
        // The new commit is not part of an older merge into the main branch.
        git::word(&root, &["merge-base", &task.base, &task.before], LIMIT)?
    } else {
        task.base.clone()
    };
    let span = format!("{base}..{head}");
    let log = git::run(&root, &["log", "-40", "--format=%h%x09%s", &span], LIMIT)?;
    let commits = String::from_utf8_lossy(&log)
        .lines()
        .filter_map(|line| line.split_once('\t'))
        .map(|(hash, subject)| (hash.to_owned(), subject.to_owned()))
        .collect();
    let count = git::word(&root, &["rev-list", "--count", &span], LIMIT)?;
    let count = count.parse().map_err(|_| format!("Git returned a wrong commit count: {count}"))?;
    let result = Commits { head, base, count, commits };
    trace!("edits::commits: result={result:?}");
    Ok(result)
}
