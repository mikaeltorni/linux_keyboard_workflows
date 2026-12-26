//! Draws the review map: the files of each checkout, their page coverage and the scroll bar.

use super::rows::width_of;
use crate::trace;
use std::collections::{BTreeSet, HashSet};
use std::ops::Range;

/// Cells kept free at the right edge of a scrolling list: a gap and the bar.
pub const BAR_CELLS: usize = 2;
const NAME_CELLS: usize = 24;

/// One file row.
#[derive(Debug, Clone, Default)]
pub struct File {
    pub name: String,
    /// Position in the whole task, from one.
    pub number: usize,
    pub additions: i64,
    pub deletions: i64,
    pub binary: bool,
    pub pages: usize,
    /// The pages shown so far.
    pub seen: BTreeSet<usize>,
    pub reviewed: bool,
    pub selected: bool,
}

/// The files known for one checkout.
#[derive(Debug, Clone)]
pub enum Files {
    /// Git has not answered yet.
    Loading,
    Unavailable,
    /// Only the names are known, each with its reviewed state.
    Names(Vec<(String, bool)>),
    /// This many files can be drawn with their coverage, after the notices.
    Rows(Vec<String>, usize),
}

/// One checkout of the list.
#[derive(Debug, Clone)]
pub struct Checkout {
    /// The parts of its path, starting with the root.
    pub parts: Vec<String>,
    pub feature: String,
    pub published: bool,
    /// Whether every file was reviewed.
    pub complete: bool,
    pub files: Files,
}

/// The size and place of the list.
#[derive(Debug, Clone, Copy, Default)]
pub struct View {
    pub selected: usize,
    /// The selected file, when the open review shows its files.
    pub file: Option<usize>,
    pub width: usize,
    pub height: usize,
    /// The scrolled row, or none to follow the selection.
    pub requested: Option<usize>,
}

/// A list row that is drawn only when it is visible.
enum Entry<'a> {
    Title(usize),
    Label(&'a str, &'a str, bool),
    Notice(&'a str),
    File(usize, usize),
    Line,
}

/// Color one cell. An empty cell stays empty.
///
/// Parameters: text - visible text; reviewed - whether the file was reviewed.
/// Returns: the text between its color markers.
pub fn color(text: &str, reviewed: bool) -> String {
    // Called for every row of a review, so it does not print.
    if text.is_empty() {
        return String::new();
    }
    let (start, end) = if reviewed { ('\u{e03a}', '\u{e03b}') } else { ('\u{e038}', '\u{e039}') };
    format!("{start}{text}{end}")
}

/// Keep the end of a long name on one line.
///
/// Parameters: label - name; width - available cells.
/// Returns: the name without line breaks or tabs.
fn fit(label: &str, width: usize) -> String {
    // Called for every row of a review, so it does not print.
    let mut line = String::new();
    let label = label.replace("\r\n", "\n");
    let breaks = |letter: char| {
        matches!(letter, '\n' | '\r' | '\u{b}' | '\u{c}' | '\u{1c}'..='\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}')
    };
    let mut column = 0;
    for letter in label.strip_suffix(breaks).unwrap_or(&label).chars() {
        let (letter, count) = match letter {
            '\t' => (' ', 4 - column % 4),
            letter if breaks(letter) => (' ', 1),
            letter => (letter, 1),
        };
        line.extend(std::iter::repeat_n(letter, count));
        column += count;
    }
    if width_of(&line) <= width {
        return line;
    }
    let mut rest = line.as_str();
    let extra = rest.chars().count().saturating_sub(width.saturating_sub(1));
    rest = rest.char_indices().nth(extra).map_or("", |(start, _)| &rest[start..]);
    while !rest.is_empty() && width_of(rest) >= width {
        rest = &rest[rest.chars().next().map_or(0, char::len_utf8)..];
    }
    format!("…{rest}")
}

/// Shorten a path from its start.
///
/// Parameters: path - file path; width - characters to keep.
/// Returns: the path, or an ellipsis and its end.
pub fn short(path: &str, width: usize) -> String {
    // Called for every row of a review, so it does not print.
    let count = path.chars().count();
    if count <= width {
        return path.to_owned();
    }
    let tail: String = path.chars().skip(count + 1 - width).collect();
    format!("…{tail}")
}

/// Show which pages were displayed.
///
/// Parameters: seen - page numbers from zero; pages - number of pages.
/// Returns: a dot for each page, or page ranges for a long file.
fn coverage(seen: &BTreeSet<usize>, pages: usize) -> String {
    // Called for every row of a review, so it does not print.
    if pages <= 12 {
        return (0..pages).map(|page| if seen.contains(&page) { '●' } else { '○' }).collect();
    }
    let mut ranges: Vec<(usize, usize)> = Vec::new();
    for page in seen.range(..pages).map(|page| page + 1) {
        match ranges.last_mut() {
            Some((_, end)) if *end + 1 == page => *end = page,
            _ => ranges.push((page, page)),
        }
    }
    let ranges: Vec<_> = ranges
        .into_iter()
        .map(|(start, end)| if start == end { start.to_string() } else { format!("{start}-{end}") })
        .collect();
    format!("seen {}", if ranges.is_empty() { "none".to_owned() } else { ranges.join(",") })
}

/// Draw one file in the same columns for every checkout.
///
/// Parameters: file - file; width - available cells.
/// Returns: the colored row.
pub fn file_row(file: &File, width: usize) -> String {
    // Called for every row of a review, so it does not print.
    let delta = if file.binary {
        "binary".to_owned()
    } else {
        format!("+{} -{}", file.additions, file.deletions)
    };
    let mut row = format!(
        "    {}{} {:02} {:<NAME_CELLS$} {delta:>11}  {}/{} {}",
        if file.selected { '▶' } else { ' ' },
        if file.reviewed { '✓' } else { ' ' },
        file.number,
        short(&file.name, NAME_CELLS),
        file.seen.len(),
        file.pages,
        coverage(&file.seen, file.pages),
    );
    if width_of(&row) > width {
        while !row.is_empty() && width_of(&row) >= width {
            row.pop();
        }
        row.push('…');
    }
    color(&row, file.reviewed)
}

/// Draw the title row of one checkout.
///
/// Parameters: label - name; width - cells; selected, complete, published - its state.
/// Returns: the colored row.
pub fn title(label: &str, width: usize, selected: bool, complete: bool, published: bool) -> String {
    // Called for every row of a review, so it does not print.
    let prefix = format!(
        "{}{}",
        if selected { "▶ " } else { "  " },
        if published { "Published · " } else if complete { "✓ " } else { "" },
    );
    color(&format!("{prefix}{}", fit(label, width.saturating_sub(prefix.chars().count()))), complete)
}

/// Choose the first visible row.
///
/// Parameters: requested - scrolled row, if any; total - all rows; height - visible rows;
/// group - rows of the selected checkout; focus - selected file or title row.
/// Returns: a row that keeps the window inside the list.
fn offset(requested: Option<usize>, total: usize, height: usize, group: &Range<usize>, focus: usize) -> usize {
    // Called for every key press, so it does not print.
    let wanted = match requested {
        Some(requested) => requested,
        // A checkout that fits is centered, with the odd row above it.
        None if group.len() <= height => group.start.saturating_sub((height - group.len()) / 2),
        None if focus - group.start < height => group.start,
        None => focus.saturating_sub(height / 2),
    };
    wanted.min(total.saturating_sub(height))
}

/// Find the rows covered by the scroll bar's thumb.
///
/// Parameters: offset - first visible row; total - all rows, more than height; height - visible rows.
/// Returns: the thumb's rows, which touch an end only when the list does.
fn thumb(offset: usize, total: usize, height: usize) -> Range<usize> {
    // Called for every key press, so it does not print.
    let size = (height * height / total).max(1);
    let travel = height - size;
    let mut start = (offset as f64 * travel as f64 / (total - height) as f64).round_ties_even() as usize;
    if offset > 0 && travel > 1 {
        start = start.max(1);
    }
    if offset < total - height && travel > 1 {
        start = start.min(travel - 1);
    }
    start..start + size
}

/// Name each checkout by its folder, with as many parents as tell them apart.
///
/// Parameters: checkouts - checkouts in display order.
/// Returns: one label for each.
fn labels(checkouts: &[Checkout]) -> Vec<String> {
    // Called for every key press, so it does not print.
    let deepest = checkouts.iter().map(|checkout| checkout.parts.len()).max().unwrap_or(0);
    let mut depth = 1;
    let mut result: Vec<String> = checkouts
        .iter()
        .map(|checkout| checkout.parts.last().filter(|_| checkout.parts.len() > 1).cloned().unwrap_or_default())
        .collect();
    while depth < deepest && result.iter().collect::<HashSet<_>>().len() < checkouts.len() {
        depth += 1;
        result = checkouts
            .iter()
            .map(|checkout| checkout.parts[checkout.parts.len().saturating_sub(depth)..].join("/"))
            .collect();
    }
    result
}

/// Draw the visible part of the checkout list.
///
/// Parameters: checkouts - all checkouts; view - size and place; file - measures one file of a checkout.
/// Returns: the heading and rows, and the first visible row; or why a file cannot be measured.
pub fn list<E>(
    checkouts: &[Checkout],
    view: View,
    mut file: impl FnMut(usize, usize) -> Result<File, E>,
) -> Result<(Vec<String>, usize), E> {
    trace!("list: checkouts={} view={view:?}", checkouts.len());
    let names = labels(checkouts);
    let width = view.width.saturating_sub(BAR_CELLS);
    let mut entries = Vec::new();
    let (mut group, mut focus) = (0..0, 0);
    for (index, checkout) in checkouts.iter().enumerate() {
        let start = entries.len();
        entries.push(Entry::Title(index));
        if !checkout.feature.is_empty() {
            entries.push(Entry::Label("    Feature: ", &checkout.feature, false));
        }
        let first = entries.len();
        match &checkout.files {
            Files::Loading => entries.push(Entry::Label("    ", "Loading…", false)),
            Files::Unavailable => entries.push(Entry::Label("    ", "Unavailable", false)),
            Files::Names(names) if names.is_empty() => {
                entries.push(Entry::Label("    ", "No pending changes", false));
            }
            Files::Names(names) => entries.extend(names.iter().map(|(name, reviewed)| {
                Entry::Label(if *reviewed { "    ✓ " } else { "    " }, name, *reviewed)
            })),
            Files::Rows(notices, count) => {
                entries.extend(notices.iter().map(|notice| Entry::Notice(notice)));
                entries.extend((0..*count).map(|number| Entry::File(index, number)));
            }
        }
        entries.push(Entry::Line);
        if index == view.selected {
            group = start..entries.len();
            let notices = if let Files::Rows(notices, _) = &checkout.files { notices.len() } else { 0 };
            focus = view.file.map_or(start, |file| first + notices + file);
        }
    }
    let height = view.height.saturating_sub(1).max(1);
    let offset = offset(view.requested, entries.len(), height, &group, focus);
    let bar = (entries.len() > height).then(|| thumb(offset, entries.len(), height));
    let mut result = vec![color(
        &format!(
            "WORKTREES {}/{}  Ctrl+↑/↓  Ctrl+→ skip  {}REVIEW MAP",
            view.selected + 1,
            checkouts.len(),
            if bar.is_some() { "Ctrl+wheel  " } else { "" },
        ),
        false,
    )];
    for (row, entry) in entries.iter().skip(offset).take(height).enumerate() {
        let mut cell = match entry {
            Entry::Title(index) => {
                let checkout = &checkouts[*index];
                title(&names[*index], width, *index == view.selected, checkout.complete, checkout.published)
            }
            Entry::Label(prefix, label, reviewed) => {
                color(&format!("{prefix}{}", fit(label, width.saturating_sub(prefix.chars().count()))), *reviewed)
            }
            Entry::Notice(notice) => color(notice, false),
            Entry::File(checkout, number) => file_row(&file(*checkout, *number)?, width),
            Entry::Line => color(&"─".repeat(width), false),
        };
        if let Some(bar) = &bar {
            // The color markers take no cells on screen.
            let used = width_of(cell.trim_matches(|letter| ('\u{e038}'..='\u{e03b}').contains(&letter)));
            cell.push_str(&" ".repeat((view.width - 1).saturating_sub(used)));
            cell.push_str(&color(if bar.contains(&row) { "█" } else { "│" }, false));
        }
        result.push(cell);
    }
    trace!("list: rows={} offset={offset}", result.len());
    Ok((result, offset))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build a checkout whose files can be drawn.
    ///
    /// Parameters: path - folder; feature - feature name; count - number of files.
    /// Returns: the checkout.
    fn checkout(path: &str, feature: &str, count: usize) -> Checkout {
        trace!("checkout: path={path} feature={feature} count={count}");
        let parts = std::iter::once("/").chain(path.split('/')).map(str::to_owned).collect();
        let files = Files::Rows(vec![], count);
        let result = Checkout { parts, feature: feature.into(), published: false, complete: false, files };
        trace!("checkout: result={result:?}");
        result
    }

    /// The thumb is proportional, whole, and touches an end only when the list does.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn thumb_tracks_the_visible_part() {
        trace!("thumb_tracks_the_visible_part: parameters=none");
        for (total, height) in [(11, 10), (241, 27), (5000, 40)] {
            let thumbs: Vec<_> = (0..=total - height).map(|offset| thumb(offset, total, height)).collect();
            assert!(thumbs.iter().all(|thumb| thumb.len() == (height * height / total).max(1)));
            assert!(thumbs.windows(2).all(|pair| pair[0].start <= pair[1].start));
            assert_eq!((thumbs[0].start, thumbs.last().unwrap().end), (0, height));
            if height > 10 {
                assert!(thumbs[1].start > 0 && thumbs[thumbs.len() - 2].end < height);
            }
        }
        trace!("thumb_tracks_the_visible_part: result=()");
    }

    /// Every selected file stays visible below a feature name in a short list.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn selected_file_stays_visible_below_a_feature() {
        trace!("selected_file_stays_visible_below_a_feature: parameters=none");
        let checkouts = [checkout("w/one", "app/export", 12), checkout("w/two", "", 0)];
        for selected in 0..12 {
            let view = View { file: Some(selected), width: 40, height: 5, ..View::default() };
            let (rows, _) = list(&checkouts, view, |_, number| {
                Ok::<_, ()>(File { name: format!("f{number}"), number, selected: number == selected, ..File::default() })
            })
            .unwrap();
            assert!(rows.iter().any(|row| row.contains('▶')), "file {selected}: {rows:?}");
            assert_eq!(rows.len(), 5);
        }
        trace!("selected_file_stays_visible_below_a_feature: result=()");
    }

    /// Equal folder names show enough parents, and names keep their end within the width.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn labels_and_names_stay_distinct() {
        trace!("labels_and_names_stay_distinct: parameters=none");
        assert_eq!(labels(&[checkout("a/app", "", 0), checkout("b/app", "", 0)]), ["a/app", "b/app"]);
        assert_eq!(fit("one\ttwo\r\nthree\n", 40), "one two three");
        assert_eq!(fit("日本語日本語", 6), "…本語");
        assert_eq!(short("src/very/long.py", 8), "…long.py");
        assert_eq!(coverage(&BTreeSet::from([0, 1, 4]), 13), "seen 1-2,5");
        assert_eq!(coverage(&BTreeSet::new(), 13), "seen none");
        trace!("labels_and_names_stay_distinct: result=()");
    }
}
