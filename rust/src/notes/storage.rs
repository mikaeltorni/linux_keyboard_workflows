//! Choice of the notes document that a command works on.

use super::{lock, paths, registry::Registry, session, store::Store, sync, text::strip, Outcome};
use crate::trace;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

/// Folder holding the running application's copy of the notes.
const SESSION_FOLDER: &str = ".notes-session";
/// Longest wait for tmux or Git to answer a question.
const QUERY_LIMIT: Duration = Duration::from_secs(2);

/// Open the notes a command was asked to read.
///
/// Parameters: requested - file named by the user, if any.
/// Returns: its store, or the store shared with the running application.
pub fn open(requested: Option<&Path>) -> Outcome<Store> {
    trace!("storage::open: requested={requested:?}");
    let result = match requested {
        Some(path) => {
            let path = paths::expand_user(path);
            let folder = path.parent().unwrap_or(Path::new(""));
            let project = match folder.file_name() {
                Some(name) if name == SESSION_FOLDER => folder.parent().unwrap_or(folder),
                _ => folder,
            };
            store(&json_path(&path), project, project.join("notes.txt"))
        }
        None => shared(&project_dir()?)?,
    };
    trace!("storage::open: result={result:?}");
    Ok(result)
}

/// Open a named document for changes, including the shared project catalogue.
///
/// Parameters: requested - file named by the user.
/// Returns: its store, or why it could not be prepared.
pub fn writable(requested: &Path) -> Outcome<Store> {
    trace!("storage::writable: requested={}", requested.display());
    let result =
        Store { registry: Registry::discover(Some(built_from())), ..open(Some(requested))? };
    trace!("storage::writable: result={result:?}");
    Ok(result)
}

/// Find the repository that receives changes to a document.
///
/// Parameters: document - path of the changed notes.
/// Returns: its settings when the document is the application's copy of the repository's notes.
pub fn repository(document: &Path) -> Outcome<Option<sync::Config>> {
    trace!("storage::repository: document={}", document.display());
    let folder = document.parent().unwrap_or(Path::new(""));
    let project = if folder.ends_with(SESSION_FOLDER) { folder.join("..") } else { folder.into() };
    let session = session_path(&project);
    let shared = paths::physical(document)? == paths::physical(&session)?;
    let result = sync::Config::load().filter(|_| shared);
    trace!("storage::repository: result={result:?}");
    Ok(result)
}

/// Name the running application's copy of the notes.
///
/// Parameters: project - application folder.
/// Returns: the configured path or the standard one.
fn session_path(project: &Path) -> PathBuf {
    trace!("storage::session_path: project={}", project.display());
    let result = variable("KBW_NOTES_SESSION_FILE")
        .unwrap_or_else(|| project.join(SESSION_FOLDER).join("notes.json"));
    trace!("storage::session_path: result={}", result.display());
    result
}

/// Name the checkout this program was built from; the installed program is a copy.
///
/// Parameters: none.
/// Returns: the checkout's folder.
fn built_from() -> &'static Path {
    trace!("storage::built_from: parameters=none");
    let result = Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap_or(Path::new("/"));
    trace!("storage::built_from: result={}", result.display());
    result
}

/// Describe a document with the text files it can be imported from.
///
/// Parameters: path - document; project - application folder; legacy - old text file.
/// Returns: the store.
fn store(path: &Path, project: &Path, legacy: PathBuf) -> Store {
    trace!("storage::store: path={} project={}", path.display(), project.display());
    let result = Store {
        path: path.to_owned(),
        legacy_current: Some(legacy),
        legacy_used: Some(project.join("used_notes.txt")),
        registry: None,
    };
    trace!("storage::store: result={result:?}");
    result
}

/// Name the document that replaced an old text file.
///
/// Parameters: path - document or text file.
/// Returns: the document's path.
fn json_path(path: &Path) -> PathBuf {
    trace!("storage::json_path: path={}", path.display());
    let old = path.extension().is_some_and(|extension| extension == "txt");
    let result = if old { path.with_extension("json") } else { path.to_owned() };
    trace!("storage::json_path: result={}", result.display());
    result
}

/// Open the notes of the running application, updating its repository first.
///
/// Parameters: project - application folder.
/// Returns: the store, or why it could not be prepared.
fn shared(project: &Path) -> Outcome<Store> {
    trace!("storage::shared: project={}", project.display());
    if let Some(path) = variable("KBW_NOTES_FILE").map(|path| paths::expand_user(&path)) {
        if !belongs_elsewhere(&path, project)? {
            let result = store(&json_path(&path), project, path);
            trace!("storage::shared: result={result:?}");
            return Ok(result);
        }
    }
    let session = session_path(project);
    let config = sync::Config::load();
    if let Some(Err(error)) = config.as_ref().map(sync::pull) {
        // The local notes are still usable.
        eprintln!("pa: notes were not fully synchronized: {error}");
    }
    let saved = config.map_or(project.to_owned(), |config| config.repo_dir).join("notes.json");
    if !session.exists() {
        seed(&saved, &session)?;
    }
    let result = store(&session, project, project.join("notes.txt"));
    trace!("storage::shared: result={result:?}");
    Ok(result)
}

/// Read a path from the environment.
///
/// Parameters: name - variable name.
/// Returns: its value, or nothing when unset or empty.
fn variable(name: &str) -> Option<PathBuf> {
    trace!("storage::variable: name={name}");
    let result = std::env::var_os(name).filter(|value| !value.is_empty()).map(PathBuf::from);
    trace!("storage::variable: result={result:?}");
    result
}

/// Report whether a document is another checkout's session copy.
///
/// Parameters: path - document; project - this application's folder.
/// Returns: whether it must be ignored, or why its folder could not be found.
fn belongs_elsewhere(path: &Path, project: &Path) -> Outcome<bool> {
    trace!("storage::belongs_elsewhere: path={} project={}", path.display(), project.display());
    let folder = path.parent().filter(|folder| folder.ends_with(SESSION_FOLDER));
    let owner = folder.map(|folder| folder.join(".."));
    let result = match owner {
        Some(owner) => paths::physical(&owner)? != paths::physical(project)?,
        None => false,
    };
    trace!("storage::belongs_elsewhere: result={result}");
    Ok(result)
}

/// Create the session copy and record which saved document it came from.
///
/// Parameters: saved - document in permanent storage; session - copy to create.
/// Returns: unit, or why it could not be created.
fn seed(saved: &Path, session: &Path) -> Outcome<()> {
    trace!("storage::seed: saved={} session={}", saved.display(), session.display());
    let held = lock::documents(&[saved, session])?;
    // The application can create the copy while this command waits.
    if !session.exists() {
        session::copy(&held, session, saved, session::Copy::Load)?;
    }
    trace!("storage::seed: result=()");
    Ok(())
}

/// Find the application folder whose notes are in use.
///
/// Parameters: none.
/// Returns: the active worktree, the configured folder, or the main checkout of this program.
fn project_dir() -> Outcome<PathBuf> {
    trace!("storage::project_dir: parameters=none");
    let configured = std::env::var("KBW_PROJECT_DIR").unwrap_or_default();
    let configured = Some(strip(&configured)).filter(|path| !path.is_empty()).map(PathBuf::from);
    let result = match active_worktree().or(configured) {
        Some(path) => paths::physical(&path)?,
        None => {
            let built = built_from();
            main_checkout(built).unwrap_or_else(|| built.to_owned())
        }
    };
    trace!("storage::project_dir: result={}", result.display());
    Ok(result)
}

/// Read the worktree that the running application uses for agent terminals.
///
/// Parameters: none.
/// Returns: the folder, or nothing when none is active.
fn active_worktree() -> Option<PathBuf> {
    trace!("storage::active_worktree: parameters=none");
    let session = std::env::var_os("KBW_TMUX_SESSION").unwrap_or("phrase_automation".into());
    let name = "KBW_ACTIVE_WORKTREE";
    let mut tmux = Command::new("tmux");
    tmux.args(["show-environment", "-t"]).arg(session).arg(name);
    let value = answer(tmux);
    let folder = value.as_deref().and_then(|value| value.strip_prefix(name)?.strip_prefix('='));
    let result =
        folder.map(|path| paths::expand_user(Path::new(path))).filter(|path| path.is_dir());
    trace!("storage::active_worktree: result={result:?}");
    result
}

/// Find the main checkout shared by a repository's worktrees.
///
/// Parameters: checkout - any checkout of the repository.
/// Returns: the main checkout, or nothing outside a repository.
fn main_checkout(checkout: &Path) -> Option<PathBuf> {
    trace!("storage::main_checkout: checkout={}", checkout.display());
    let mut git = Command::new("git");
    git.arg("-C").arg(checkout).args(["rev-parse", "--git-common-dir"]);
    let shared = answer(git).and_then(|path| paths::resolve(&checkout.join(path)).ok());
    let result =
        shared.and_then(|path| path.parent().map(PathBuf::from)).filter(|path| path.is_dir());
    trace!("storage::main_checkout: result={result:?}");
    result
}

/// Ask a program a short question.
///
/// Parameters: command - the program with its operands.
/// Returns: the trimmed answer, or nothing when it fails, stays silent or takes too long.
fn answer(mut command: Command) -> Option<String> {
    trace!("storage::answer: command={command:?}");
    command.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null());
    let mut child = command.spawn().ok()?;
    let started = Instant::now();
    while child.try_wait().ok()?.is_none() {
        if started.elapsed() > QUERY_LIMIT {
            let _ = child.kill();
            let _ = child.wait();
            trace!("storage::answer: result=None");
            return None;
        }
        std::thread::sleep(Duration::from_millis(1));
    }
    let output = child.wait_with_output().ok().filter(|output| output.status.success())?;
    let text = String::from_utf8_lossy(&output.stdout).trim().to_owned();
    let result = Some(text).filter(|text| !text.is_empty());
    trace!("storage::answer: result={result:?}");
    result
}
