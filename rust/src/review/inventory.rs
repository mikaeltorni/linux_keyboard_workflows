//! Counts the changed lines and files between two commits.
use super::{decode_path, encode_path, git};
use crate::trace;
use serde::{Deserialize, Serialize};
use std::time::Duration;

/// The commits to compare.
#[derive(Debug, Deserialize)]
pub struct Request {
    /// Checkout, with one character per byte.
    path: String,
    base: String,
    head: String,
    /// Longest wait for Git, in seconds.
    timeout: f64,
}

/// Changed lines and files.
#[derive(Debug, Default, PartialEq, Serialize)]
pub struct Inventory {
    added: u64,
    removed: u64,
    /// New names, sorted, with one character per byte.
    paths: Vec<String>,
}

/// Add up the output of `git diff --numstat -z`.
///
/// Parameters: output - Git's records. A renamed file has an empty name, then its old and new names.
/// Returns: the totals, or that a record is malformed.
fn parse(output: &[u8]) -> Result<Inventory, String> {
    trace!("inventory::parse: bytes={}", output.len());
    let malformed = || "Git returned an unreadable list of changes".to_owned();
    let mut result = Inventory::default();
    let mut fields = output.split(|byte| *byte == 0);
    while let Some(record) = fields.next() {
        if record.is_empty() {
            continue;
        }
        let mut columns = record.splitn(3, |byte| *byte == b'\t');
        let mut column = || columns.next().ok_or_else(malformed);
        let (added, removed, mut name) = (column()?, column()?, column()?);
        if name.is_empty() {
            name = fields.nth(1).filter(|name| !name.is_empty()).ok_or_else(malformed)?;
        }
        // Git shows `-` instead of line counts for a binary file.
        if added != b"-" {
            let count = |text: &[u8]| String::from_utf8_lossy(text).parse::<u64>().map_err(|_| malformed());
            result.added += count(added)?;
            result.removed += count(removed)?;
        }
        result.paths.push(encode_path(name));
    }
    result.paths.sort();
    trace!("inventory::parse: result={result:?}");
    Ok(result)
}

/// Count the changes between two commits.
///
/// Parameters: request - checkout and commits.
/// Returns: the totals, or what failed.
pub fn measure(request: &Request) -> Result<Inventory, String> {
    trace!("inventory::measure: request={request:?}");
    let span = format!("{}..{}", request.base, request.head);
    let arguments = ["diff", "--no-ext-diff", "--no-color", "--find-renames", "--numstat", "-z", &span, "--"];
    let output = git::run(&decode_path(&request.path), &arguments, Duration::from_secs_f64(request.timeout))?;
    let result = parse(&output)?;
    trace!("inventory::measure: result={result:?}");
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Renames, binary files and odd names are read, and cut-off records are refused.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn reads_records() {
        trace!("tests::reads_records: parameters=none");
        let output = b"3\t1\tz\xe9\0-\t-\timage\x005\t2\t\0old\0new\0";
        let paths = ["image", "new", "z\u{e9}"].map(str::to_owned).to_vec();
        assert_eq!(parse(output).unwrap(), Inventory { added: 8, removed: 3, paths });
        assert_eq!(parse(b"").unwrap(), Inventory::default());
        for broken in [&b"3\t1"[..], b"x\t1\tname\0", b"1\t1\t\0old\0"] {
            assert!(parse(broken).is_err());
        }
        trace!("tests::reads_records: result=()");
    }
}
