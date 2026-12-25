//! Clones the Git URL on the desktop clipboard into `~/projects`.
//!
//! The `gcl` hotkey runs it inside a new kitty terminal, so Git's progress and
//! password prompts use that terminal.

use keyboard_workflows::trace;
use std::process::{Command, ExitCode};

/// Clipboard readers, tried in order; X11 follows Wayland.
const READERS: [&[&str]; 4] = [
    &["wl-paste", "-n"],
    &["wl-paste"],
    &["xclip", "-selection", "clipboard", "-o"],
    &["xsel", "--clipboard", "--output"],
];
const READER_TIMEOUT_SECONDS: &str = "1.5";

/// Clone the copied repository.
///
/// Parameters: none.
/// Returns: Git's exit status, 2 for other clipboard text, or 1 for system errors.
fn main() -> ExitCode {
    trace!("main: parameters=none");
    let url = read_clipboard();
    let code = if is_repository_url(&url) {
        clone(&url).unwrap_or_else(|error| {
            eprintln!("Git clone could not start: {error}");
            1
        })
    } else {
        eprintln!("Copy a Git repository URL to the clipboard, then press §gcl again.");
        2
    };
    trace!("main: code={code}");
    ExitCode::from(code)
}

/// Read the clipboard, but not the primary selection.
///
/// Parameters: none.
/// Returns: the trimmed text, empty when no reader works.
fn read_clipboard() -> String {
    trace!("read_clipboard: parameters=none");
    let text = READERS.iter().find_map(|reader| {
        // A reader can wait forever for an application that stopped responding.
        let output = Command::new("timeout")
            .arg(READER_TIMEOUT_SECONDS)
            .args(*reader)
            .output()
            .ok()?;
        let text = output.status.success().then_some(output.stdout)?;
        Some(String::from_utf8(text).ok()?.trim().to_owned())
    });
    // Clone URLs can include credentials, so the text is never traced.
    trace!("read_clipboard: found={}", text.is_some());
    text.unwrap_or_default()
}

/// Test for one Git URL: `scheme://…`, or `[user@]host:path` over SSH.
///
/// `host::path` is refused because Git would run it as a remote helper command.
///
/// Parameters: text - trimmed clipboard text.
/// Returns: true when Git can treat it as a repository address.
fn is_repository_url(text: &str) -> bool {
    let is_name = |name: &str, extra: &str| {
        !name.is_empty()
            && name
                .chars()
                .all(|c| c.is_alphanumeric() || c == '_' || extra.contains(c))
    };
    let single_word = !text.contains(|c: char| c.is_whitespace() || c.is_control());
    let split_host = |rest: &str| match rest.strip_prefix('[') {
        Some(address) => address.split_once("]:").is_some_and(|(address, path)| {
            !address.is_empty()
                && address.chars().all(|c| c.is_ascii_hexdigit() || c == ':')
                && has_path(path)
        }),
        None => rest
            .split_once(':')
            .is_some_and(|(host, path)| is_name(host, ".-") && has_path(path)),
    };
    let with_user = text
        .split_once('@')
        .is_some_and(|(user, rest)| is_name(user, ".+-") && split_host(rest));
    let result = single_word && !text.starts_with('-') && (with_user || split_host(text));
    trace!("is_repository_url: result={result}");
    result
}

/// Test the part after the host.
///
/// Parameters: path - text after the first separator.
/// Returns: true unless it is empty or starts a remote helper address.
fn has_path(path: &str) -> bool {
    let result = !path.is_empty() && !path.starts_with(':');
    trace!("has_path: result={result}");
    result
}

/// Run Git in the projects folder.
///
/// Parameters: url - validated repository address, possibly with credentials.
/// Returns: Git's exit status, or an error when it could not start.
fn clone(url: &str) -> std::io::Result<u8> {
    trace!("clone: url=<clipboard text>");
    let home = std::env::home_dir().ok_or_else(|| std::io::Error::other("no home folder"))?;
    let projects = home.join("projects");
    std::fs::create_dir_all(&projects)?;
    let status = Command::new("git")
        .args(["clone", "--", url])
        .current_dir(projects)
        .status()?;
    let code = status
        .code()
        .and_then(|code| u8::try_from(code).ok())
        .unwrap_or(1);
    trace!("clone: code={code}");
    Ok(code)
}
