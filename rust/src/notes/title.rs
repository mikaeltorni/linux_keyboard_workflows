//! Agent window titles saved on notes as their task summary.

use crate::trace;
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
    pub worktree: String,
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
        .map(|summary| Title { summary: summary.into(), worktree: worktree.into() });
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
    let result = (known && !summary.is_empty())
        .then(|| Title { summary: summary.into(), worktree: worktree.into() });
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

/// Report whether text is a title written by Agent Command Center.
///
/// Parameters: raw - window title or saved task summary.
/// Returns: whether it has one of the known forms.
pub fn is_agent(raw: &str) -> bool {
    trace!("title::is_agent: raw={raw:?}");
    let title = printable(raw);
    let result = title.starts_with('🪟') || title.contains(" · ") || split(&title).is_some();
    trace!("title::is_agent: result={result}");
    result
}
