//! Shows files that Git does not track yet as additions.
use super::patch::{File, Line};
use super::{git, join};
use crate::trace;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::PermissionsExt;
use std::path::Path;
use std::time::Duration;

/// List untracked files, without the scratch folder of a linked worktree.
///
/// Parameters: root - checkout; limit - longest wait for Git.
/// Returns: names, or what Git reported.
pub fn names(root: &Path, limit: Duration) -> Result<Vec<Vec<u8>>, String> {
    trace!("untracked::names: root={}", root.display());
    let output = git::run(root, &["ls-files", "--others", "--exclude-standard", "-z"], limit)?;
    let mut result = git::names(&output);
    if root.join(".git").is_file() {
        result.retain(|name| !name.starts_with(b"tmp/"));
    }
    trace!("untracked::names: result={}", result.len());
    Ok(result)
}

/// Read one untracked file. The target of a link is shown, never followed.
///
/// Parameters: root - checkout; name - file name.
/// Returns: the file, or why it cannot be read.
pub fn read(root: &Path, name: &[u8]) -> Result<File, String> {
    trace!("untracked::read: name={}", name.len());
    let path = join(root, name);
    let explain = |error: std::io::Error| format!("{}: {error}", path.display());
    let mut result = File {
        path: name.to_vec(),
        old_path: b"/dev/null".to_vec(),
        status: "untracked",
        lines: Vec::new(),
        additions: 0,
        deletions: 0,
        binary: false,
    };
    let kind = path.symlink_metadata().map_err(explain)?;
    if kind.is_symlink() {
        let target = path.read_link().map_err(explain)?;
        let text = String::from_utf8_lossy(target.as_os_str().as_bytes()).into_owned();
        result.lines = vec![
            Line("hunk", "@@ -0,0 +1 @@".to_owned(), None, None),
            Line("added", text, None, Some(1)),
        ];
        result.additions = 1;
    } else if kind.is_dir() {
        // Git lists a repository inside this one as a folder.
        result.binary = true;
    } else {
        let data = std::fs::read(&path).map_err(explain)?;
        result.binary = data.contains(&0);
        if !result.binary && !data.is_empty() {
            let text = String::from_utf8_lossy(&data);
            let content = super::lines(&text);
            result.additions = content.len();
            result.lines.push(Line("hunk", format!("@@ -0,0 +1,{} @@", content.len()), None, None));
            result.lines.extend(
                content.iter().enumerate().map(|(index, line)| {
                    Line("added", (*line).to_owned(), None, Some(index + 1))
                }),
            );
        }
    }
    trace!("untracked::read: result={}", result.lines.len());
    Ok(result)
}

/// Name the mode Git would record for a file.
///
/// Parameters: path - file.
/// Returns: the mode digits.
fn mode(path: &Path) -> &'static str {
    trace!("untracked::mode: path={}", path.display());
    let result = match path.symlink_metadata() {
        Ok(data) if data.is_symlink() => "120000",
        Ok(data) if data.permissions().mode() & 0o100 != 0 => "100755",
        _ => "100644",
    };
    trace!("untracked::mode: result={result}");
    result
}

/// Write one untracked file as a patch.
///
/// Parameters: root - checkout; name - file name.
/// Returns: patch text, or why the file cannot be read.
pub fn patch(root: &Path, name: &[u8]) -> Result<String, String> {
    trace!("untracked::patch: name={}", name.len());
    let shown = String::from_utf8_lossy(name);
    let mode = mode(&join(root, name));
    let mut result = format!(
        "diff --git a/{shown} b/{shown}\nnew file mode {mode}\n--- /dev/null\n+++ b/{shown}\n"
    );
    for Line(kind, text, _, _) in read(root, name)?.lines {
        result.push_str(if kind == "added" { "+" } else { "" });
        result.push_str(&text);
        result.push('\n');
    }
    trace!("untracked::patch: result={}", result.len());
    Ok(result)
}
