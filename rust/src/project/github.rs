//! Asks GitHub about the repository behind a checkout, through the `gh` program.
use super::{checkout, query};
use crate::command;
use crate::trace;
use regex::Regex;
use serde::Serialize;
use serde_json::Value;
use std::path::Path;
use std::sync::LazyLock;
use std::time::Duration;

/// Longest wait for one answer from GitHub.
const LIMIT: Duration = Duration::from_secs(8);

/// Web and SSH addresses of a GitHub repository.
static ADDRESSES: LazyLock<[Regex; 2]> = LazyLock::new(|| {
    [
        r"(?i)^(?:https?://|git://|ssh://git@)github\.com[:/]+([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
        r"(?i)^git@github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?/?$",
    ]
    .map(|pattern| Regex::new(pattern).expect("fixed pattern"))
});

/// Stars and forks of a repository.
#[derive(Serialize, Debug, PartialEq)]
pub struct Stats {
    stars: u64,
    forks: u64,
    repo_slug: String,
}

/// Read OWNER/NAME from a remote address.
///
/// Parameters: address - address of a remote; it can hold credentials, so it is not traced.
/// Returns: OWNER/NAME, or nothing when the address is not on GitHub.
pub fn slug(address: &str) -> Option<String> {
    trace!("github::slug: length={}", address.len());
    let found = ADDRESSES.iter().find_map(|pattern| pattern.captures(address.trim()));
    let result = found.and_then(|found| {
        let name = found[2].strip_suffix(".git").unwrap_or(&found[2]);
        (!name.is_empty()).then(|| format!("{}/{name}", &found[1]))
    });
    trace!("github::slug: result={result:?}");
    result
}

/// Name the GitHub repository that a checkout comes from.
///
/// Parameters: path - project folder.
/// Returns: OWNER/NAME of the origin remote, or nothing without one on GitHub.
pub fn origin(path: &Path) -> Option<String> {
    trace!("github::origin: path={}", path.display());
    let result = query(path, &["remote", "get-url", "origin"]).and_then(|address| slug(&address));
    trace!("github::origin: result={result:?}");
    result
}

/// Ask `gh` one question from inside a checkout.
///
/// Parameters: folder - checkout; arguments - operands of gh.
/// Returns: the printed answer, or why there is none.
fn ask(folder: &Path, arguments: &[&str]) -> Result<String, String> {
    trace!("github::ask: folder={} arguments={arguments:?}", folder.display());
    let output = command::run("gh", folder, arguments, LIMIT)?;
    let result = String::from_utf8_lossy(&output).trim().to_owned();
    trace!("github::ask: length={}", result.len());
    Ok(result)
}

/// Read both counts from an answer of the repository API.
///
/// Parameters: text - JSON answer; repo_slug - OWNER/NAME.
/// Returns: the counts, or why the answer is not usable.
fn parse_stats(text: &str, repo_slug: String) -> Result<Stats, String> {
    trace!("github::parse_stats: length={} repo_slug={repo_slug}", text.len());
    let answer: Value = serde_json::from_str(text).map_err(|error| format!("invalid answer: {error}"))?;
    let count = |name: &str| answer[name].as_u64().ok_or_else(|| format!("invalid {name}"));
    let result = Stats { stars: count("stargazers_count")?, forks: count("forks_count")?, repo_slug };
    trace!("github::parse_stats: result={result:?}");
    Ok(result)
}

/// Read the stars and forks of a project.
///
/// Parameters: path - project folder.
/// Returns: the counts, or why GitHub gave none.
pub fn stats(path: &Path) -> Result<Stats, String> {
    trace!("github::stats: path={}", path.display());
    let folder = checkout(&path.to_string_lossy()).ok_or("not a Git checkout")?;
    let repo_slug = origin(&folder).ok_or("origin is not on GitHub")?;
    let text = ask(&folder, &["api", &format!("repos/{repo_slug}")])?;
    let result = parse_stats(&text, repo_slug)?;
    trace!("github::stats: result={result:?}");
    Ok(result)
}

/// Tell whether a project is private or public on GitHub.
///
/// Only a clear answer counts. Anything else is an error, so that nobody mistakes
/// an unknown repository for a private one.
///
/// Parameters: path - project folder.
/// Returns: "private" or "public", or why this is unknown.
pub fn visibility(path: &Path) -> Result<&'static str, String> {
    trace!("github::visibility: path={}", path.display());
    let answer = ask(path, &["repo", "view", "--json", "visibility", "--jq", ".visibility"])?;
    let result = match answer.to_uppercase().as_str() {
        "PRIVATE" => "private",
        "PUBLIC" => "public",
        other => return Err(format!("unexpected visibility {other:?}")),
    };
    trace!("github::visibility: result={result}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Read web and SSH addresses, and refuse other hosts.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn reads_repository_addresses() {
        trace!("reads_repository_addresses: parameters=none");
        for address in [
            "git@github.com:acme/app.git",
            "https://github.com/acme/app",
            "HTTPS://GitHub.com/acme/app.GIT/",
            "ssh://git@github.com/acme/app.git\n",
        ] {
            assert_eq!(slug(address).as_deref(), Some("acme/app"), "{address}");
        }
        for address in ["", "https://gitlab.com/acme/app", "https://github.com/acme", "git@github.com:a/b/c"] {
            assert_eq!(slug(address), None, "{address}");
        }
        trace!("reads_repository_addresses: result=()");
    }

    /// Accept whole counts only.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn refuses_invalid_counts() {
        trace!("refuses_invalid_counts: parameters=none");
        let parse = |text: &str| parse_stats(text, "acme/app".into());
        let expected = Stats { stars: 12, forks: 3, repo_slug: "acme/app".into() };
        assert_eq!(parse(r#"{"stargazers_count":12,"forks_count":3}"#), Ok(expected));
        for text in [r#"{"stargazers_count":true,"forks_count":3}"#, r#"{"stargazers_count":1,"forks_count":-1}"#, "[]", ""] {
            assert!(parse(text).is_err(), "{text}");
        }
        trace!("refuses_invalid_counts: result=()");
    }
}
