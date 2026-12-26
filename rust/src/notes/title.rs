//! Agent window titles saved on notes as their task summary.

use super::Outcome;
use crate::trace;
use serde::Deserialize;
use serde_json::{json, Value};
use unicode_properties::{GeneralCategory, GeneralCategoryGroup, UnicodeGeneralCategory};

/// Worktree label Agent Command Center shows for a main checkout.
pub const MAIN_CHECKOUT: &str = "no worktree";
/// Change types that a worktree folder name can contain.
const CHANGE_TYPES: [&str; 11] = [
    "feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert",
];

/// Parts of a title that identify the agent's work.
#[derive(Debug, PartialEq)]
pub struct Title {
    pub summary: String,
    pub project: Option<String>,
    pub worktree: String,
}

#[derive(Deserialize)]
struct Request {
    operation: String,
    raw: Vec<u32>,
}

/// Remove unprintable characters and repeated spaces.
///
/// Parameters: raw - window title.
/// Returns: the title on one line.
fn printable(raw: &str) -> String {
    trace!("title::printable: raw={raw:?}");
    let kept: String = raw.chars().filter(|character| is_printable(*character)).collect();
    let words: Vec<&str> = kept.split(' ').filter(|word| !word.is_empty()).collect();
    let result = words.join(" ");
    trace!("title::printable: result={result:?}");
    result
}

/// Report whether Python would call a character printable.
///
/// Parameters: character - the character to classify.
/// Returns: false for controls, unassigned characters and every space but the plain one.
pub fn is_printable(character: char) -> bool {
    trace!("title::is_printable: character={character:?}");
    let result = character == ' '
        || !matches!(
            character.general_category_group(),
            GeneralCategoryGroup::Other | GeneralCategoryGroup::Separator
        ) && character.general_category() != GeneralCategory::Unassigned;
    trace!("title::is_printable: result={result}");
    result
}

/// Split `summary - worktree` or the older `summary - project - worktree`.
///
/// The summary can contain ` - ` itself, so fields are taken from the right.
///
/// Parameters: raw - window title.
/// Returns: its parts, or nothing for a title Agent Command Center did not write.
pub fn split(raw: &str) -> Option<Title> {
    trace!("title::split: raw={raw:?}");
    let title = printable(raw);
    let title = without_count(title.strip_prefix('🪟').unwrap_or(&title).trim());
    let result = with_project(&title).or_else(|| without_project(&title));
    trace!("title::split: result={result:?}");
    result
}

/// Read the form that names a project.
///
/// Parameters: title - cleaned title.
/// Returns: its parts, or nothing when the title has another form.
fn with_project(title: &str) -> Option<Title> {
    trace!("title::with_project: title={title:?}");
    let mut fields = title.rsplitn(3, " - ").map(str::trim);
    let (last, project, summary) = (fields.next()?, fields.next(), fields.next());
    let worktree = folder(last);
    let named = project.is_some_and(|name| !name.is_empty() && !name.contains(' '));
    let usable = !worktree.is_empty() && (!worktree.contains(' ') || worktree == MAIN_CHECKOUT);
    let result = summary
        .filter(|summary| named && usable && !summary.is_empty())
        .map(|summary| Title {
            summary: summary.into(),
            project: project.map(str::to_owned),
            worktree: worktree.into(),
        });
    trace!("title::with_project: result={result:?}");
    result
}

/// Read the form without a project, which needs a recognizable worktree.
///
/// Parameters: title - cleaned title.
/// Returns: its parts, or nothing for ordinary text containing a dash.
fn without_project(title: &str) -> Option<Title> {
    trace!("title::without_project: title={title:?}");
    let (summary, last) = title.rsplit_once(" - ")?;
    let (summary, worktree) = (summary.trim(), folder(last));
    let known = worktree == MAIN_CHECKOUT
        || worktree.starts_with("wt-")
        || worktree.contains("-wt-")
        || is_worktree_name(worktree);
    let result = (known && !summary.is_empty()).then(|| Title {
        summary: summary.into(),
        project: None,
        worktree: worktree.into(),
    });
    trace!("title::without_project: result={result:?}");
    result
}

/// Drop a bracketed note after the worktree name.
///
/// Parameters: field - last field of a title.
/// Returns: the worktree name.
fn folder(field: &str) -> &str {
    trace!("title::folder: field={field:?}");
    let result = field.split(" [").next().unwrap_or_default().trim();
    trace!("title::folder: result={result:?}");
    result
}

/// Remove the ` ·N` session count at the end or before a final bracketed note.
///
/// Parameters: title - cleaned title.
/// Returns: the title without its count.
fn without_count(title: &str) -> String {
    trace!("title::without_count: title={title:?}");
    let mut result = title.to_owned();
    for (start, mark) in title.match_indices(" ·") {
        let count = &title[start + mark.len()..];
        let tail = count.trim_start_matches(|digit: char| digit.is_ascii_digit());
        let note = tail.strip_prefix(" [").and_then(|note| note.strip_suffix(']'));
        let ends = tail.is_empty() || note.is_some_and(|note| !note.contains(']'));
        if ends && tail.len() < count.len() && !count.starts_with('0') {
            result = format!("{}{tail}", &title[..start]);
            break;
        }
    }
    trace!("title::without_count: result={result:?}");
    result
}

/// Report whether a name has the form `project_type-feature`.
///
/// Parameters: name - worktree folder name.
/// Returns: whether it has that form.
fn is_worktree_name(name: &str) -> bool {
    trace!("title::is_worktree_name: name={name:?}");
    let allowed = |character: char| character.is_ascii_alphanumeric() || "_.-".contains(character);
    let starts_well = |text: &str| text.starts_with(|first: char| first.is_ascii_alphanumeric());
    let result = name.chars().all(allowed)
        && starts_well(name)
        && name.match_indices('_').any(|(index, _)| {
            name[index + 1..].split_once('-').is_some_and(|(change, feature)| {
                CHANGE_TYPES.contains(&change) && starts_well(feature)
            })
        });
    trace!("title::is_worktree_name: result={result}");
    result
}

/// Split input and result needed to reproduce delegated Python diagnostics.
type Diagnostic = Option<(String, Option<Title>)>;

/// Classify a title and retain any delegated split for the facade.
///
/// Parameters: raw - window title or saved task summary.
/// Returns: classification and optional split input/result.
fn is_agent_detail(raw: &str) -> (bool, Diagnostic) {
    trace!("title::is_agent_detail: raw_chars={}", raw.chars().count());
    let title = printable(raw);
    let (result, diagnostic) = if title.is_empty() {
        (false, None)
    } else if title.starts_with('🪟') || title.contains(" · ") {
        (true, None)
    } else {
        let parts = split(&title);
        let result = parts.is_some();
        (result, Some((title, parts)))
    };
    trace!("title::is_agent_detail: result={result}");
    (result, diagnostic)
}

/// Report whether text is a title written by Agent Command Center.
///
/// Parameters: raw - window title or saved task summary.
/// Returns: whether it has one of the known forms.
pub fn is_agent(raw: &str) -> bool {
    trace!("title::is_agent: raw_chars={}", raw.chars().count());
    let (result, _diagnostic) = is_agent_detail(raw);
    trace!("title::is_agent: result={result}");
    result
}

/// Sanitize a title and retain any delegated split for the facade.
///
/// Parameters: raw - window title or saved task summary.
/// Returns: display text and optional split input/result.
fn sanitize_detail(raw: &str) -> (String, Diagnostic) {
    trace!("title::sanitize_detail: raw_chars={}", raw.chars().count());
    let title = printable(raw);
    let title = title.strip_prefix('🪟').unwrap_or(&title).trim();
    let (title, dot_separator) = title
        .split_once(" · ")
        .map_or((title, false), |(title, _context)| (title, true));
    let title = title.trim();
    let mut result = title.to_owned();
    let mut diagnostic = None;
    if !dot_separator {
        let parts = split(title);
        if let Some(parts) = parts.as_ref() {
            if parts.worktree == MAIN_CHECKOUT
                || parts.project.as_deref() == Some(parts.worktree.as_str())
            {
                result = parts.summary.clone();
            } else {
                result = format!("{} - {}", parts.summary, parts.worktree);
            }
        }
        diagnostic = Some((title.to_owned(), parts));
    }
    let result: String = result.chars().take(255).collect();
    trace!(
        "title::sanitize_detail: result_chars={}",
        result.chars().count()
    );
    (result, diagnostic)
}

/// Format an agent title for notes rows and corner toasts.
///
/// Parameters: raw - window title or saved task summary.
/// Returns: display text truncated to 255 Unicode code points.
pub fn sanitize(raw: &str) -> String {
    trace!("title::sanitize: raw_chars={}", raw.chars().count());
    let (result, _diagnostic) = sanitize_detail(raw);
    trace!("title::sanitize: result_chars={}", result.chars().count());
    result
}

/// Convert owned title fields to their public JSON representation.
///
/// Parameters: title - parsed summary, optional project, and worktree.
/// Returns: a three-item JSON array.
fn fields(title: Title) -> Value {
    trace!("title::fields: parameters=<title>");
    let result = json!([title.summary, title.project, title.worktree]);
    trace!("title::fields: result=ok");
    result
}

/// Encode optional delegated-split diagnostics for the Python facade.
///
/// Parameters: diagnostic - split input and optional parsed fields.
/// Returns: a diagnostic object, or null when no split occurred.
fn diagnostic_json(diagnostic: Diagnostic) -> Value {
    let present = diagnostic.is_some();
    trace!("title::diagnostic_json: present={present}");
    let result = diagnostic.map_or(
        Value::Null,
        |(raw, parts)| json!({"raw": raw, "result": parts.map(fields)}),
    );
    trace!("title::diagnostic_json: result=ok");
    result
}

/// Validate and decode the facade's Unicode code-point transport.
///
/// Parameters: raw - code points supplied by Python.
/// Returns: title text; surrogate code points are omitted as unprintable.
fn text(raw: &[u32]) -> Outcome<String> {
    validate(raw)?;
    let mut result = String::new();
    for &point in raw {
        if let Some(character) = char::from_u32(point) {
            result.push(character);
        }
    }
    Ok(result)
}

/// Accept only values Python's chr() can represent.
///
/// Parameters: raw - code points supplied by Python.
/// Returns: unit on success, or an error above U+10FFFF.
fn validate(raw: &[u32]) -> Outcome<()> {
    if raw.iter().any(|&point| point > 0x10ffff) {
        Err("agent title code point out of range".into())
    } else {
        Ok(())
    }
}

/// Dispatch one public agent-title operation through the native bridge.
///
/// Parameters: arguments - operation name and raw Unicode code points.
/// Returns: split fields, classification, sanitized text, or a request error.
pub fn answer(arguments: Value) -> Outcome<Value> {
    trace!("title::answer: parameters=<operation,raw>");
    let request: Request = serde_json::from_value(arguments).map_err(|error| error.to_string())?;
    let raw = text(&request.raw)?;
    let result = match request.operation.as_str() {
        "split" => Ok(split(&raw).map(fields).unwrap_or(Value::Null)),
        "is_agent" => Ok(json!(is_agent(&raw))),
        "is_agent_detail" => {
            let (result, diagnostic) = is_agent_detail(&raw);
            Ok(json!({"result": result, "diagnostic": diagnostic_json(diagnostic)}))
        }
        "sanitize" => Ok(json!(sanitize(&raw))),
        "sanitize_detail" => {
            let (result, diagnostic) = sanitize_detail(&raw);
            Ok(json!({"result": result, "diagnostic": diagnostic_json(diagnostic)}))
        }
        _ => Err("unknown agent title operation".into()),
    };
    trace!(
        "title::answer: result={}",
        if result.is_ok() { "ok" } else { "error" }
    );
    result
}

#[cfg(test)]
mod tests {
    use super::answer;
    use crate::trace;
    use serde_json::{json, Value};

    /// Convert fixed test text to transport code points.
    /// Parameters: text - fixed test input.
    /// Returns: Unicode code points for a native request.
    fn points(text: &str) -> Vec<u32> {
        trace!("points: parameters={text:?}");
        let result: Vec<u32> = text.chars().map(u32::from).collect();
        trace!("points: result_points={}", result.len());
        result
    }

    /// Check split, classification, sanitizing, counts, and surrogate edges.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn answers_public_title_boundaries() {
        trace!("answers_public_title_boundaries: parameters=none");
        let raw = points("Align done toast - phrase_automation - pa-wt-feat-toast");
        assert_eq!(
            answer(json!({"operation": "split", "raw": raw.clone()})).unwrap(),
            json!(["Align done toast", "phrase_automation", "pa-wt-feat-toast"])
        );
        assert_eq!(
            answer(json!({"operation": "sanitize", "raw": raw})).unwrap(),
            json!("Align done toast - pa-wt-feat-toast")
        );
        let raw = points("GitHub commit graph - claude_feat-commit-graph [↑1 ↓2]");
        assert_eq!(
            answer(json!({"operation": "split", "raw": raw})).unwrap(),
            json!(["GitHub commit graph", null, "claude_feat-commit-graph"])
        );
        let raw = points("🪟Align done toast - phrase_automation - no worktree");
        assert_eq!(
            answer(json!({"operation": "sanitize", "raw": raw})).unwrap(),
            json!("Align done toast")
        );
        let raw = points("Align task · phrase_automation · feature/align");
        assert_eq!(
            answer(json!({"operation": "is_agent", "raw": raw.clone()})).unwrap(),
            json!(true)
        );
        assert_eq!(
            answer(json!({"operation": "sanitize", "raw": raw})).unwrap(),
            json!("Align task")
        );
        let raw = points("Fix bug - mk - no worktree ·2 [↑1]");
        assert_eq!(
            answer(json!({"operation": "split", "raw": raw})).unwrap(),
            json!(["Fix bug", "mk", "no worktree"])
        );
        let mut raw = points("Align task - mk - no worktree");
        raw.insert(5, 0xd800);
        assert_eq!(
            answer(json!({"operation": "split", "raw": raw})).unwrap(),
            json!(["Align task", "mk", "no worktree"])
        );
        let raw = points(&"x".repeat(300));
        assert_eq!(
            answer(json!({"operation": "sanitize", "raw": raw})).unwrap(),
            json!("x".repeat(255))
        );
        trace!("answers_public_title_boundaries: result=ok");
    }

    /// Check when detail replies contain delegated split diagnostics.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn preserves_delegated_split_diagnostics() {
        trace!("preserves_delegated_split_diagnostics: parameters=none");
        let raw = points("Fix bug - mk - no worktree ·2");
        let reply = answer(json!({"operation": "is_agent_detail", "raw": raw})).unwrap();
        assert_eq!(reply["result"], json!(true));
        assert_eq!(
            reply["diagnostic"]["raw"],
            json!("Fix bug - mk - no worktree ·2")
        );
        assert_eq!(
            reply["diagnostic"]["result"],
            json!(["Fix bug", "mk", "no worktree"])
        );
        let raw = points("Align task · phrase_automation · feature/align");
        let reply = answer(json!({"operation": "is_agent_detail", "raw": raw.clone()})).unwrap();
        assert_eq!(reply["diagnostic"], Value::Null);
        let reply = answer(json!({"operation": "sanitize_detail", "raw": raw})).unwrap();
        assert_eq!(reply["diagnostic"], Value::Null);
        let raw = points("Align done toast - phrase_automation - pa-wt-feat-toast");
        let reply = answer(json!({"operation": "sanitize_detail", "raw": raw})).unwrap();
        assert_eq!(
            reply["result"],
            json!("Align done toast - pa-wt-feat-toast")
        );
        assert_eq!(
            reply["diagnostic"]["raw"],
            json!("Align done toast - phrase_automation - pa-wt-feat-toast")
        );
        assert_eq!(
            reply["diagnostic"]["result"],
            json!(["Align done toast", "phrase_automation", "pa-wt-feat-toast"])
        );
        trace!("preserves_delegated_split_diagnostics: result=ok");
    }

    /// Check malformed operations and code-point requests.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn rejects_malformed_requests() {
        trace!("rejects_malformed_requests: parameters=none");
        assert!(answer(json!({"operation": "unknown", "raw": []})).is_err());
        assert!(answer(json!({"operation": "split", "raw": [0x110000]})).is_err());
        assert!(answer(json!({"operation": "split"})).is_err());
        trace!("rejects_malformed_requests: result=ok");
    }
}
