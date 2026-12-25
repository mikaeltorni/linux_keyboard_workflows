//! Incremental backups: a full first archive, then only changed units.

use super::{cache, parent_of, seven_zip, target};
use crate::trace;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::collections::{BTreeMap, HashSet};
use std::ffi::{OsStr, OsString};
use std::fs;
use std::io;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

/// Folders whose direct children are backed up as separate units.
const WORKSPACE_DIRECTORIES: [&str; 2] = [".workspaces", ".worktrees"];
const NANOSECONDS: i128 = 1_000_000_000;

/// Device and inode, which change when a directory is replaced.
type Identity = [u64; 2];
type Workspaces = BTreeMap<String, Identity>;

/// What the previous successful backup covered.
#[derive(Debug)]
struct Checkpoint {
    started_ns: i128,
    workspaces: Workspaces,
}

/// Back up the source and advance its checkpoint after success only.
///
/// Parameters: source - resolved source directory.
/// Returns: zero, also when nothing changed, or an error message.
pub fn run(source: &Path) -> Result<u8, String> {
    trace!("run: source={}", source.display());
    let parent = parent_of(source).map_err(|_| "Zip partial requires a directory with a parent")?;
    let executable = seven_zip::require()?;
    let code = back_up(source, parent, &executable)
        .map_err(|error| format!("partial backup failed: {error}"))?;
    trace!("run: code={code}");
    Ok(code)
}

/// Select, archive and record the changed units of one source.
///
/// Parameters: source - resolved source directory; parent - archive directory;
/// executable - 7z path.
/// Returns: zero or the failed operation's error.
fn back_up(source: &Path, parent: &Path, executable: &Path) -> io::Result<u8> {
    trace!(
        "back_up: source={}, parent={}, executable={}",
        source.display(),
        parent.display(),
        executable.display()
    );
    let index = resolve(&cache::index_path())?;
    let state = cache::state_directory(&index);
    fs::create_dir_all(&state)?;
    let key = format!("{:x}", Sha256::digest(source.as_os_str().as_bytes()));
    let checkpoint = state.join(format!("{key}.json"));
    let ignored = HashSet::from([state.clone(), index.clone()]);
    let _lock = cache::lock(&state.join(format!("{key}.lock")))?;
    if index.starts_with(source) && !index.exists() {
        // Create the shared index before the timestamp, so its appearance does not
        // look like a new edit in the source.
        fs::File::create(&index)?;
    }
    // Edits made during this run are picked up by the next one.
    let started_ns = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(io::Error::other)?
        .as_nanos();
    let source_identity = identity(&fs::metadata(source)?);
    let previous = read_checkpoint(&checkpoint, source_identity);
    let workspaces = find_workspaces(source)?;
    let paths = select(source, previous.as_ref(), &workspaces, &ignored)?;
    if paths.is_empty() {
        println!("No changes to back up in {}", source.display());
        trace!("back_up: code=0");
        return Ok(0);
    }
    let archive = write_archive(source, parent, executable, &paths, &ignored)?;
    let state_text = json!({
        "source": source_identity,
        "started_ns": started_ns as u64,
        "workspaces": workspaces,
    });
    cache::replace(&checkpoint, &state_text.to_string())?;
    cache::record(source, &archive);
    println!("Created {}", archive.display());
    trace!("back_up: code=0");
    Ok(0)
}

/// Resolve symlinks in a path whose last parts may not exist yet.
///
/// Parameters: path - path to resolve.
/// Returns: the absolute path with existing parents resolved.
fn resolve(path: &Path) -> io::Result<PathBuf> {
    trace!("resolve: path={}", path.display());
    let absolute = std::path::absolute(path)?;
    let resolved = match absolute.canonicalize() {
        Ok(resolved) => resolved,
        Err(_) => match (absolute.parent(), absolute.file_name()) {
            (Some(parent), Some(name)) => resolve(parent)?.join(name),
            _ => absolute,
        },
    };
    trace!("resolve: resolved={}", resolved.display());
    Ok(resolved)
}

/// Return the identity of a file.
///
/// Parameters: info - file metadata.
/// Returns: its device and inode.
fn identity(info: &fs::Metadata) -> Identity {
    trace!("identity: device={}, inode={}", info.dev(), info.ino());
    [info.dev(), info.ino()]
}

/// Read the last successful checkpoint.
///
/// Parameters: path - checkpoint file; source - current source identity.
/// Returns: the checkpoint, or None when a full backup is needed.
fn read_checkpoint(path: &Path, source: Identity) -> Option<Checkpoint> {
    trace!(
        "read_checkpoint: path={}, source={source:?}",
        path.display()
    );
    let checkpoint = fs::read(path)
        .ok()
        .and_then(|bytes| serde_json::from_slice::<Value>(&bytes).ok())
        .and_then(|state| parse_checkpoint(&state, source));
    trace!("read_checkpoint: checkpoint={checkpoint:?}");
    checkpoint
}

/// Convert stored JSON into a checkpoint of the same source.
///
/// Parameters: state - stored JSON; source - current source identity.
/// Returns: the checkpoint, or None when it is damaged or for another directory.
fn parse_checkpoint(state: &Value, source: Identity) -> Option<Checkpoint> {
    trace!("parse_checkpoint: state={state}, source={source:?}");
    if state.get("source")? != &json!(source) {
        trace!("parse_checkpoint: checkpoint=None");
        return None;
    }
    let started_ns = i128::from(state.get("started_ns")?.as_i64()?);
    let mut workspaces = Workspaces::new();
    for (name, value) in state.get("workspaces")?.as_object()? {
        // An unreadable identity counts as a replaced folder.
        let pair = [0, 1].map(|index| value.get(index).and_then(Value::as_u64));
        if let [Some(device), Some(inode)] = pair {
            workspaces.insert(name.clone(), [device, inode]);
        }
    }
    let checkpoint = Checkpoint {
        started_ns,
        workspaces,
    };
    trace!("parse_checkpoint: checkpoint={checkpoint:?}");
    Some(checkpoint)
}

/// Find the workspace containers directly inside the source.
///
/// Parameters: source - resolved source directory.
/// Returns: container names with their identities.
fn find_workspaces(source: &Path) -> io::Result<Workspaces> {
    trace!("find_workspaces: source={}", source.display());
    let mut workspaces = Workspaces::new();
    for name in WORKSPACE_DIRECTORIES {
        match fs::symlink_metadata(source.join(name)) {
            Ok(info) if info.is_dir() => {
                workspaces.insert(name.into(), identity(&info));
            }
            Ok(_) => {}
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
    }
    trace!("find_workspaces: workspaces={workspaces:?}");
    Ok(workspaces)
}

/// Test a backup unit for edits without following links or reading contents.
///
/// Parameters: path - file or folder; started_ns - previous backup start;
/// ignored - bookkeeping paths.
/// Returns: true when anything inside changed.
fn modified_since(path: PathBuf, started_ns: i128, ignored: &HashSet<PathBuf>) -> io::Result<bool> {
    trace!(
        "modified_since: path={}, started_ns={started_ns}, ignored={ignored:?}",
        path.display()
    );
    let mut pending = vec![path];
    while let Some(path) = pending.pop() {
        let info = fs::symlink_metadata(&path)?;
        // ctime also changes on writes, renames and metadata edits after which a
        // tool restored the original mtime.
        if i128::from(info.ctime()) * NANOSECONDS + i128::from(info.ctime_nsec()) >= started_ns {
            trace!("modified_since: modified=true");
            return Ok(true);
        }
        if info.is_dir() {
            for entry in fs::read_dir(&path)? {
                let child = entry?.path();
                if !ignored.contains(&child) {
                    pending.push(child);
                }
            }
        }
    }
    trace!("modified_since: modified=false");
    Ok(false)
}

/// Select what this backup must contain.
///
/// Parameters: source - resolved source directory; previous - last checkpoint;
/// workspaces - current containers; ignored - bookkeeping paths.
/// Returns: paths relative to the source, or a dot for a full backup.
fn select(
    source: &Path,
    previous: Option<&Checkpoint>,
    workspaces: &Workspaces,
    ignored: &HashSet<PathBuf>,
) -> io::Result<Vec<OsString>> {
    trace!(
        "select: source={}, previous={previous:?}, workspaces={workspaces:?}, ignored={ignored:?}",
        source.display()
    );
    let Some(previous) = previous else {
        trace!("select: paths=[\".\"]");
        return Ok(vec![".".into()]);
    };
    let mut paths = Vec::new();
    for entry in fs::read_dir(source)? {
        let child = entry?;
        let name = child.file_name();
        if ignored.contains(&child.path()) {
            continue;
        }
        let workspace = name
            .to_str()
            .and_then(|name| workspaces.get_key_value(name));
        let Some((workspace, current)) = workspace else {
            if modified_since(child.path(), previous.started_ns, ignored)? {
                paths.push(name);
            }
            continue;
        };
        let replaced = previous.workspaces.get(workspace) != Some(current);
        let mut members = 0;
        for member in fs::read_dir(child.path())? {
            let member = member?;
            if ignored.contains(&member.path()) {
                continue;
            }
            members += 1;
            if replaced || modified_since(member.path(), previous.started_ns, ignored)? {
                paths.push(Path::new(&name).join(member.file_name()).into_os_string());
            }
        }
        if replaced && members == 0 {
            paths.push(name);
        }
    }
    trace!("select: paths={paths:?}");
    Ok(paths)
}

/// A private directory beside the archive, removed when dropped.
struct Scratch(PathBuf);

impl Scratch {
    /// Create a uniquely named directory only the owner can read.
    ///
    /// Parameters: parent - directory that will hold the archive.
    /// Returns: the scratch directory or the creation error.
    fn create(parent: &Path) -> io::Result<Self> {
        trace!("Scratch::create: parent={}", parent.display());
        let mut template = parent.join(".zp-XXXXXX").into_os_string().into_vec();
        template.push(0);
        // SAFETY: `template` is NUL-terminated and writable, as mkdtemp requires.
        if unsafe { libc::mkdtemp(template.as_mut_ptr().cast()) }.is_null() {
            return Err(io::Error::last_os_error());
        }
        template.pop();
        let scratch = Self(OsString::from_vec(template).into());
        trace!("Scratch::create: path={}", scratch.0.display());
        Ok(scratch)
    }
}

impl Drop for Scratch {
    /// Remove the directory with any unfinished archive.
    ///
    /// Parameters: self - scratch directory.
    /// Returns: nothing; a leftover is reported on stderr.
    fn drop(&mut self) {
        trace!("Scratch::drop: path={}", self.0.display());
        if let Err(error) = fs::remove_dir_all(&self.0) {
            eprintln!("pa: could not remove {}: {error}", self.0.display());
        }
        trace!("Scratch::drop: result=()");
    }
}

/// Test whether 7z would change a name read from a list file.
///
/// Parameters: path - selected relative path.
/// Returns: true when it must be passed as an argument instead.
fn needs_argument(path: &OsStr) -> bool {
    trace!("needs_argument: path={path:?}");
    let text = path.to_string_lossy();
    // 7z reads list files as UTF-8, trims lines and removes quotes.
    let needed = path.to_str().is_none() || text.contains(['\n', '\r', '"']) || text.trim() != text;
    trace!("needs_argument: needed={needed}");
    needed
}

/// Build the archive aside and publish it only after complete success.
///
/// Parameters: source - resolved source directory; parent - archive directory;
/// executable - 7z path; paths - selection; ignored - bookkeeping paths.
/// Returns: the published path or the failed operation's error.
fn write_archive(
    source: &Path,
    parent: &Path,
    executable: &Path,
    paths: &[OsString],
    ignored: &HashSet<PathBuf>,
) -> io::Result<PathBuf> {
    trace!(
        "write_archive: source={}, parent={}, executable={}, paths={paths:?}, ignored={ignored:?}",
        source.display(),
        parent.display(),
        executable.display()
    );
    let scratch = Scratch::create(parent)?;
    let staged = scratch.0.join("backup.7z");
    let mut command = seven_zip::add_command(executable, source);
    command.args(["-spd", "-snl"]);
    for path in ignored {
        if let Ok(relative) = path.strip_prefix(source) {
            let mut switch = OsString::from("-x!");
            switch.push(relative);
            command.arg(switch);
        }
    }
    command.arg(&staged);
    // A list file keeps large selections below the system's argument limit.
    let (literal, listed): (Vec<_>, Vec<_>) = paths.iter().partition(|path| needs_argument(path));
    if !listed.is_empty() {
        let list = scratch.0.join("paths.txt");
        let mut lines = Vec::new();
        for path in listed {
            lines.extend_from_slice(path.as_bytes());
            lines.push(b'\n');
        }
        fs::write(&list, lines)?;
        let mut argument = OsString::from("@");
        argument.push(list);
        command.arg(argument);
    }
    if !literal.is_empty() {
        command.arg("--").args(literal);
    }
    let status = command.status()?;
    if !status.success() {
        return Err(io::Error::other(format!("7z stopped with {status}")));
    }
    let archive = loop {
        let archive = target::free_path(parent, source).map_err(io::Error::other)?;
        match fs::hard_link(&staged, &archive) {
            Ok(()) => break archive,
            Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(error),
        }
    };
    trace!("write_archive: archive={}", archive.display());
    Ok(archive)
}
