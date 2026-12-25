//! Calls to the 7z program.

use crate::trace;
use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::process::Command;

/// Fastest settings that still use every CPU: LZMA2 at level 1 with one block per
/// file, and an uncompressed header, whose compression otherwise holds the
/// progress at 100% on large trees.
const COMPRESSION: [&str; 4] = ["-m0=lzma2", "-mx=1", "-ms=off", "-mhc=off"];
/// Non-fatal exit code, for example when a file was locked or unreadable.
const WARNING_EXIT: i32 = 1;

/// Find 7z on PATH.
///
/// Parameters: none.
/// Returns: the executable path, or an installation hint.
pub fn require() -> Result<PathBuf, String> {
    trace!("require: parameters=none");
    let executable = std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default())
        .map(|directory| directory.join("7z"))
        .find(|path| is_executable(path))
        .ok_or("7z is not installed or not on PATH; install p7zip-full (e.g. `sudo apt install p7zip-full`).")?;
    trace!("require: executable={}", executable.display());
    Ok(executable)
}

/// Test whether a path is an executable file.
///
/// Parameters: path - candidate program.
/// Returns: true when it is a regular file with an execute bit.
fn is_executable(path: &Path) -> bool {
    use std::os::unix::fs::PermissionsExt;
    trace!("is_executable: path={}", path.display());
    let executable = path
        .metadata()
        .is_ok_and(|info| info.is_file() && info.permissions().mode() & 0o111 != 0);
    trace!("is_executable: executable={executable}");
    executable
}

/// Count the CPUs this process may use.
///
/// Parameters: none.
/// Returns: a positive thread count.
pub fn threads() -> usize {
    trace!("threads: parameters=none");
    let count = std::thread::available_parallelism().map_or(1, usize::from);
    trace!("threads: count={count}");
    count
}

/// Start an archive command with the shared compression settings.
///
/// Parameters: executable - 7z path; source - directory 7z runs in.
/// Returns: a command ready for selection arguments.
pub fn add_command(executable: &Path, source: &Path) -> Command {
    trace!(
        "add_command: executable={}, source={}",
        executable.display(),
        source.display()
    );
    let mut command = Command::new(executable);
    command
        .arg("a")
        .args(COMPRESSION)
        .arg(format!("-mmt={}", threads()))
        .current_dir(source);
    trace!("add_command: command={command:?}");
    command
}

/// Archive a directory's contents, accepting 7z warnings when a file was written.
///
/// Parameters: executable - 7z path; source - directory to archive; archive - new
/// file; exclusions - extra switches.
/// Returns: unit, or an error when 7z failed or wrote nothing.
pub fn create(
    executable: &Path,
    source: &Path,
    archive: &Path,
    exclusions: &[&str],
) -> Result<(), String> {
    trace!(
        "create: executable={}, source={}, archive={}, exclusions={exclusions:?}",
        executable.display(),
        source.display(),
        archive.display()
    );
    let status = add_command(executable, source)
        .args(exclusions)
        .args([archive.as_os_str(), OsStr::new(".")])
        .status()
        .map_err(|error| format!("could not start 7z: {error}"))?;
    match status.code() {
        Some(0) => {}
        Some(WARNING_EXIT) if archive.is_file() => println!(
            "Warning: 7z finished with non-fatal warnings (exit {WARNING_EXIT}); \
             archive exists. Some files may have been skipped."
        ),
        Some(WARNING_EXIT) => {
            return Err(format!(
                "7z reported warnings but no archive file was created: {}",
                archive.display()
            ))
        }
        _ => {
            return Err(format!(
                "7z failed with a fatal exit code ({status}): {}",
                archive.display()
            ))
        }
    }
    trace!("create: result=()");
    Ok(())
}

/// Check the integrity of one archive.
///
/// Parameters: executable - 7z path; archive - file to check.
/// Returns: unit, or an error when 7z reports a problem.
pub fn test(executable: &Path, archive: &Path) -> Result<(), String> {
    trace!(
        "test: executable={}, archive={}",
        executable.display(),
        archive.display()
    );
    let status = Command::new(executable)
        .arg("t")
        .arg(format!("-mmt={}", threads()))
        .arg(archive)
        .status()
        .map_err(|error| format!("could not start 7z: {error}"))?;
    if !status.success() {
        return Err(format!(
            "integrity test failed ({status}): {}",
            archive.display()
        ));
    }
    trace!("test: result=()");
    Ok(())
}
