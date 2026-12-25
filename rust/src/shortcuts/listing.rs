//! Text list of every shortcut.

use super::Binding;
use crate::trace;

/// Lay out shortcuts under their groups.
///
/// Parameters: bindings - shortcuts in configuration order.
/// Returns: the text; shortcuts without a group come last, ordered by keys.
pub fn format(bindings: &[Binding]) -> String {
    trace!("listing::format: bindings={}", bindings.len());
    let mut lines = vec!["Available Phrase Automation Commands".to_owned(), "=".repeat(38)];
    if bindings.is_empty() {
        lines.push("(no commands configured)".into());
    }
    let mut groups: Vec<(&str, Vec<&Binding>)> = Vec::new();
    let mut others = Vec::new();
    for binding in bindings {
        match binding.group.as_deref().filter(|group| !group.is_empty()) {
            None => others.push(binding),
            Some(name) => match groups.iter_mut().find(|(group, _)| *group == name) {
                Some((_, members)) => members.push(binding),
                None => groups.push((name, vec![binding])),
            },
        }
    }
    others.sort_by_cached_key(|binding| caseless::default_case_fold_str(&binding.sequence));
    if !others.is_empty() {
        groups.push(("UNCATEGORIZED", others));
    }
    for (name, members) in groups {
        lines.push(String::new());
        lines.push(format!("=== {name} ==="));
        lines.extend(members.into_iter().map(line));
    }
    let result = lines.join("\n");
    trace!("listing::format: result=<{} bytes>", result.len());
    result
}

/// Lay out one shortcut.
///
/// Parameters: binding - the shortcut.
/// Returns: its keys, project and description.
fn line(binding: &Binding) -> String {
    trace!("listing::line: sequence={}", binding.sequence);
    let result = match binding.project_name.as_deref().filter(|name| !name.is_empty()) {
        Some(name) => format!("{} - {name} - {}", binding.sequence, binding.description),
        None => format!("{} - {}", binding.sequence, binding.description),
    };
    trace!("listing::line: result={result}");
    result
}
