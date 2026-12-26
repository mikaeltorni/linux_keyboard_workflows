//! Remembers Git answers that can never change, because full commit IDs fix them.
//!
//! Refs, remotes and settings are never kept, so approvals and pushes always see the current ones.
use crate::trace;
use std::collections::HashMap;
use std::sync::{LazyLock, Mutex};

/// Most text to keep, in bytes. Everything is dropped when it is exceeded.
const CAPACITY: usize = 16 << 20;
/// Longest answer worth keeping, in bytes.
const LONGEST: usize = 200_000;
/// Options that add whatever the refs name at that moment.
const OPEN: [&str; 9] =
    ["--all", "--branches", "--tags", "--remotes", "--glob", "--stdin", "--reflog", "--walk-reflogs", "-g"];
/// Commands that only read commits.
const COMMANDS: [&str; 5] = ["rev-list", "log", "show", "diff", "rev-parse"];

/// Answers by checkout and operands.
#[derive(Default)]
struct Memory {
    answers: HashMap<(String, Vec<String>), String>,
    bytes: usize,
}

static MEMORY: LazyLock<Mutex<Memory>> = LazyLock::new(Mutex::default);

/// Tell whether one operand names commits by full ID only.
///
/// Parameters: operand - revision or range.
/// Returns: whether its meaning can never change.
fn is_fixed(operand: &str) -> bool {
    trace!("pinned::is_fixed: operand={operand}");
    let result = operand.trim_start_matches('^').replace("...", "..").split("..").all(|name| {
        let id = name.strip_suffix("^1").or_else(|| name.strip_suffix("^{tree}")).unwrap_or(name);
        id.len() == 40 && id.bytes().all(|byte| byte.is_ascii_hexdigit())
    });
    trace!("pinned::is_fixed: result={result}");
    result
}

/// Tell whether the answer to a command can be kept.
///
/// Parameters: arguments - Git operands.
/// Returns: whether it reads commits named by full ID and nothing else.
fn is_lasting(arguments: &[&str]) -> bool {
    trace!("pinned::is_lasting: arguments={arguments:?}");
    let mut operands = arguments.iter().skip(1).filter(|item| !item.starts_with('-')).peekable();
    // A diff of one commit would read the working files.
    let enough = arguments.first() != Some(&"diff") || operands.clone().count() == 2;
    let result = arguments.first().is_some_and(|name| COMMANDS.contains(name))
        && enough
        && !arguments.iter().any(|item| OPEN.contains(&item.split('=').next().unwrap_or(item)))
        && operands.peek().is_some()
        && operands.all(|operand| is_fixed(operand));
    trace!("pinned::is_lasting: result={result}");
    result
}

/// Answer from memory, or ask Git and keep a lasting answer.
///
/// Parameters: folder - checkout; arguments - Git operands; ask - runs Git.
/// Returns: Git's answer, or nothing when it failed. Failures are never kept.
pub fn answer(folder: &str, arguments: &[&str], ask: impl FnOnce() -> Option<String>) -> Option<String> {
    trace!("pinned::answer: folder={folder} arguments={arguments:?}");
    let result = if is_lasting(arguments) {
        let key = (folder.to_owned(), arguments.iter().map(|item| (*item).to_owned()).collect());
        let known = MEMORY.lock().ok().and_then(|memory| memory.answers.get(&key).cloned());
        known.or_else(|| {
            // Git runs without the lock, so one slow repository does not delay another.
            let found = ask()?;
            if let Ok(mut memory) = MEMORY.lock() {
                let size = found.len() + key.1.iter().map(String::len).sum::<usize>();
                if memory.bytes + size > CAPACITY {
                    *memory = Memory::default();
                }
                if size <= LONGEST && memory.answers.insert(key, found.clone()).is_none() {
                    memory.bytes += size;
                }
            }
            Some(found)
        })
    } else {
        ask()
    };
    trace!("pinned::answer: result={:?}", result.as_ref().map(String::len));
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Keep only what full commit IDs decide, and never a failure.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn keeps_only_lasting_answers() {
        trace!("keeps_only_lasting_answers: parameters=none");
        let id = "a".repeat(40);
        let (range, parent, other) = (format!("{id}..{id}"), format!("{id}^1"), format!("^{id}"));
        let both = format!("{id}...{id}");
        let lasting: [&[&str]; 5] = [
            &["rev-list", "--left-right", "--count", &both],
            &["rev-list", "--count", &range],
            &["rev-parse", &parent],
            &["rev-list", "--max-count=1", &id, &other, "--"],
            &["diff", "--binary", &id, &id],
        ];
        for arguments in lasting {
            assert!(is_lasting(arguments), "{arguments:?}");
        }
        let moving = format!("{id}..HEAD");
        let changing: [&[&str]; 10] = [
            &["rev-list", &id, "--not", "--remotes"],
            &["rev-list", &id, "--glob=refs/x"],
            &["rev-parse", "--verify", "refs/heads/master"],
            &["rev-parse", "--verify", "HEAD^{commit}"],
            &["rev-list", &moving],
            &["rev-list", "--all"],
            &["diff", &id],
            &["for-each-ref", &id],
            &["update-ref", &id, &id],
            &["show", "abc1234"],
        ];
        for arguments in changing {
            assert!(!is_lasting(arguments), "{arguments:?}");
        }
        assert_eq!(answer("/pinned-test", lasting[0], || None), None);
        assert_eq!(answer("/pinned-test", lasting[0], || Some("1".into())), Some("1".into()));
        assert_eq!(answer("/pinned-test", lasting[0], || Some("2".into())), Some("1".into()));
        assert_eq!(answer("/another", lasting[0], || Some("2".into())), Some("2".into()));
        trace!("keeps_only_lasting_answers: result=()");
    }
}
