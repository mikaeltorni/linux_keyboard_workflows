//! Copies the OpenRouter key between env files. Key values are never traced.

use crate::trace;
use std::fs::{self, OpenOptions, Permissions};
use std::io::{self, Write};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::Path;

const KEY_NAME: &str = "OPENROUTER_API_KEY";
const PRIVATE_MODE: u32 = 0o600;

/// Copy only the OpenRouter key, keeping every other line of the target.
///
/// Parameters: source - env file holding the key; target - env file to update.
/// Returns: unit, or a message when the key is missing or a file fails.
pub fn copy(source: &Path, target: &Path) -> Result<(), String> {
    trace!(
        "copy: source={}, target={}",
        source.display(),
        target.display()
    );
    let text = fs::read_to_string(source)
        .map_err(|error| format!("could not read {}: {error}", source.display()))?;
    let key_line = text
        .lines()
        .map(str::trim)
        .find(|line| is_key_line(line))
        .ok_or_else(|| format!("{KEY_NAME} is not set in {}", source.display()))?;
    let current = match fs::read_to_string(target) {
        Ok(current) => current,
        Err(error) if error.kind() == io::ErrorKind::NotFound => String::new(),
        Err(error) => return Err(format!("could not read {}: {error}", target.display())),
    };
    let mut lines: Vec<&str> = current.lines().filter(|line| !is_key_line(line)).collect();
    lines.push(key_line);
    write_private(target, &(lines.join("\n") + "\n"))
        .map_err(|error| format!("could not write {}: {error}", target.display()))?;
    trace!("copy: result=()");
    Ok(())
}

/// Test whether an env line assigns the OpenRouter key.
///
/// Parameters: line - one line, optionally starting with `export`.
/// Returns: true for an assignment, false for comments and other names.
fn is_key_line(line: &str) -> bool {
    trace!("is_key_line: line=<redacted>");
    let result = line.split_once('=').is_some_and(|(name, _)| {
        let name = name.trim();
        name.strip_prefix("export ").unwrap_or(name).trim() == KEY_NAME
    });
    trace!("is_key_line: result={result}");
    result
}

/// Replace a file's text, restricting access before the text is written.
///
/// Parameters: path - file, created with its folder when missing; text - new content.
/// Returns: unit, or the failed operation's error.
fn write_private(path: &Path, text: &str) -> io::Result<()> {
    trace!("write_private: path={}, text=<redacted>", path.display());
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create(true)
        .truncate(false)
        .mode(PRIVATE_MODE)
        .open(path)?;
    file.set_permissions(Permissions::from_mode(PRIVATE_MODE))?;
    file.set_len(0)?;
    file.write_all(text.as_bytes())?;
    trace!("write_private: result=()");
    Ok(())
}
