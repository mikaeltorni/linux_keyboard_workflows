//! Git commands run inside the notes repository.

use crate::trace;
use std::path::Path;
use std::process::{Command, Output, Stdio};

/// The notes repository's folder.
#[derive(Clone, Copy, Debug)]
pub struct Git<'a>(pub &'a Path);

impl Git<'_> {
    /// Run Git and keep what it prints.
    ///
    /// Parameters: self - the repository; arguments - Git operands.
    /// Returns: the output, or a short description of the failure.
    pub fn run(&self, arguments: &[&str]) -> Result<String, String> {
        trace!("Git::run: self={self:?} arguments={arguments:?}");
        let output = Command::new("git")
            .args(arguments)
            .current_dir(self.0)
            .stdin(Stdio::null())
            .output();
        let result = read(output);
        trace!("Git::run: result={:?}", result.as_ref().map(|_| "<private>"));
        result
    }

    /// Read one Git setting or name.
    ///
    /// Parameters: self - the repository; arguments - Git operands.
    /// Returns: the trimmed value, or nothing when it is missing or empty.
    pub fn value(&self, arguments: &[&str]) -> Option<String> {
        trace!("Git::value: self={self:?} arguments={arguments:?}");
        let output = self.run(arguments).ok();
        let result = output.map(|text| text.trim().to_owned()).filter(|text| !text.is_empty());
        trace!("Git::value: result={result:?}");
        result
    }
}

/// Separate a finished command's output from its failure.
///
/// Parameters: output - the command's result.
/// Returns: standard output, or the first 300 characters of the error.
fn read(output: std::io::Result<Output>) -> Result<String, String> {
    trace!("git::read: output=<private>");
    let result = match output {
        Ok(output) if output.status.success() => {
            Ok(String::from_utf8_lossy(&output.stdout).into_owned())
        }
        Ok(output) => {
            let detail = String::from_utf8_lossy(&output.stderr);
            let words: Vec<&str> = detail.split_whitespace().collect();
            Err(words.join(" ").chars().take(300).collect())
        }
        Err(error) => Err(error.to_string()),
    };
    trace!("git::read: succeeded={}", result.is_ok());
    result
}

/// Ask GitHub whether a repository is private.
///
/// Parameters: git - the repository; slug - OWNER/NAME on GitHub.
/// Returns: true only when GitHub answers that it is private.
pub fn is_private(git: Git, slug: &str) -> bool {
    trace!("git::is_private: git={git:?} slug={slug}");
    let output = Command::new("gh")
        .args(["repo", "view", slug, "--json", "visibility", "--jq", ".visibility"])
        .current_dir(git.0)
        .stdin(Stdio::null())
        .output();
    let result = read(output).is_ok_and(|text| text.trim().eq_ignore_ascii_case("PRIVATE"));
    trace!("git::is_private: result={result}");
    result
}
