//! Reads the Git changes shown by the review overlay.
pub mod cells;
pub mod changes;
pub mod commit;
pub mod decline;
pub mod edits;
pub mod git;
pub mod inventory;
pub mod map;
pub mod patch;
pub mod position;
pub mod range;
pub mod reading;
pub mod rows;
pub mod sessions;
pub mod snapshot;
pub mod source;
pub mod task_folder;
pub mod untracked;

use crate::trace;
use std::ffi::OsString;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::path::{Path, PathBuf};

/// Write a path as text with one character per byte, because names need not be UTF-8.
///
/// Parameters: path - file name bytes.
/// Returns: the text form.
pub fn encode_path(path: &[u8]) -> String {
    trace!("encode_path: bytes={}", path.len());
    let result = path.iter().map(|byte| char::from(*byte)).collect();
    trace!("encode_path: result={result}");
    result
}

/// Read a path written by `encode_path` or its Python counterpart.
///
/// Parameters: text - one character per byte.
/// Returns: the path.
pub fn decode_path(text: &str) -> PathBuf {
    trace!("decode_path: text={text}");
    let bytes = text.chars().map(|letter| letter as u32 as u8).collect();
    let result = PathBuf::from(OsString::from_vec(bytes));
    trace!("decode_path: result={}", result.display());
    result
}

/// Join a repository file name to its checkout.
///
/// Parameters: root - checkout; relative - name bytes from Git.
/// Returns: the full path.
pub fn join(root: &Path, relative: &[u8]) -> PathBuf {
    trace!("join: root={} relative={}", root.display(), relative.len());
    let result = root.join(std::ffi::OsStr::from_bytes(relative));
    trace!("join: result={}", result.display());
    result
}

/// Split file text into lines as Git does, without Windows line endings.
///
/// Parameters: text - file or patch text.
/// Returns: the lines.
pub fn lines(text: &str) -> Vec<&str> {
    trace!("review::lines: bytes={}", text.len());
    let result: Vec<&str> = text.lines().collect();
    trace!("review::lines: result={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    /// Names with spaces, quotes and non-ASCII letters, and content that looks like a header.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_unusual_names_and_content() {
        trace!("reads_unusual_names_and_content: parameters=none");
        let files = patch::parse(concat!(
            "diff --git a/my file.sql b/my file.sql\n",
            "--- a/my file.sql\t\n+++ b/my file.sql\t\n@@ -1,2 +1,2 @@\n--- old note\n+++ new note\n kept\n",
            "diff --git a/two words.png b/two words.png\nBinary files a/x and b/x differ\n",
            "diff --git \"a/\\303\\244.txt\" \"b/\\303\\244.txt\"\nnew file mode 100644\n",
            "diff --git a/a/one b/b/two\nrename from a/one\nrename to b/two\n",
        ));
        let names: Vec<_> = files.iter().map(|file| String::from_utf8_lossy(&file.path)).collect();
        assert_eq!(names, ["my file.sql", "two words.png", "ä.txt", "b/two"]);
        assert_eq!(files[0].old_path, b"my file.sql");
        assert_eq!((files[0].additions, files[0].deletions), (1, 1));
        assert_eq!(files[0].lines[1], patch::Line("removed", "-- old note".into(), Some(1), None));
        assert_eq!(files[0].lines[3], patch::Line("context", "kept".into(), Some(2), Some(2)));
        assert!(files[1].binary);
        assert_eq!(files[3].old_path, b"a/one");
        trace!("reads_unusual_names_and_content: result=()");
    }

    /// A Git command that never ends is stopped, and a failure is explained.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn limits_and_explains_git() {
        trace!("limits_and_explains_git: parameters=none");
        let folder = tempfile::tempdir().unwrap();
        let slow = ["-c", "alias.wait=!sleep 5", "wait"];
        let started = std::time::Instant::now();
        let error = git::run(folder.path(), &slow, Duration::from_millis(100)).unwrap_err();
        assert!(error.contains("timed out"));
        assert!(started.elapsed() < Duration::from_secs(3));
        let error = git::run(folder.path(), &["rev-parse", "HEAD"], Duration::from_secs(9)).unwrap_err();
        assert!(error.contains("not a git repository"));
        trace!("limits_and_explains_git: result=()");
    }

    /// Any file name survives the trip to Python and back.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn keeps_every_name_byte() {
        trace!("keeps_every_name_byte: parameters=none");
        let name: Vec<u8> = (1..=255).collect();
        assert_eq!(decode_path(&encode_path(&name)).as_os_str().as_bytes(), name);
        trace!("keeps_every_name_byte: result=()");
    }
}
