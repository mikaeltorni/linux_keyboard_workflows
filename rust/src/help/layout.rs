//! Search and newspaper-style columns for the hotkey catalog.

use super::wrap::wrap;
use crate::trace;
use serde::Deserialize;

const COLUMNS: usize = 4;
const COLUMN_GUTTER: usize = 3;
const NO_MATCH: &str = "   (no hotkey matches that search)";

/// One hotkey: its keys and what they do.
#[derive(Clone, Debug, Deserialize, PartialEq)]
pub struct Entry(pub String, pub String);

/// A titled group of hotkeys, sent as `[title, [[keys, action], ...]]`.
#[derive(Clone, Debug, Deserialize, PartialEq)]
#[serde(from = "(String, Vec<Entry>)")]
pub struct Section {
    pub title: String,
    pub entries: Vec<Entry>,
}

impl From<(String, Vec<Entry>)> for Section {
    /// Name the parts of a decoded section.
    ///
    /// Parameters: (title, entries) - decoded pair.
    /// Returns: the section.
    fn from((title, entries): (String, Vec<Entry>)) -> Self {
        trace!("Section::from: title={title}, entries={}", entries.len());
        let result = Self { title, entries };
        trace!("Section::from: result={}", result.title);
        result
    }
}

/// Keep hotkeys where every search word appears in the keys, action or title.
///
/// Parameters: sections - whole catalog; query - search text, any letter case.
/// Returns: sections that still have entries, all of them for a blank query.
pub fn filter(sections: &[Section], query: &str) -> Vec<Section> {
    trace!("filter: sections={}, query={query:?}", sections.len());
    let query = query.to_lowercase();
    let terms: Vec<_> = query.split_whitespace().collect();
    let mut result = sections.to_vec();
    if !terms.is_empty() {
        for section in &mut result {
            let title = section.title.to_lowercase();
            section.entries.retain(|Entry(keys, action)| {
                let texts = [&title, &keys.to_lowercase(), &action.to_lowercase()];
                terms
                    .iter()
                    .all(|term| texts.iter().any(|text| text.contains(term)))
            });
        }
        result.retain(|section| !section.entries.is_empty());
    }
    trace!("filter: result={}", result.len());
    result
}

/// Spread the catalog over pages of up to four columns.
///
/// Parameters: sections - hotkeys to show; body - rows per page; width - column width.
/// Returns: the lines of each page, always at least one page.
pub fn pages(sections: &[Section], body: usize, width: usize) -> Vec<Vec<String>> {
    trace!(
        "pages: sections={}, body={body}, width={width}",
        sections.len()
    );
    let result: Vec<_> = if sections.is_empty() {
        vec![vec![NO_MATCH.to_owned()]]
    } else {
        columns(sections, body, width)
            .chunks(COLUMNS)
            .map(side_by_side)
            .collect()
    };
    trace!("pages: result={}", result.len());
    result
}

/// Pack sections into the shortest columns that fit one page.
///
/// Parameters: sections - at least one section; body - rows per page; width - column width.
/// Returns: the columns, more than four when one page is too small.
fn columns(sections: &[Section], body: usize, width: usize) -> Vec<Vec<String>> {
    trace!("columns: body={body}, width={width}");
    let blocks: Vec<_> = sections
        .iter()
        .map(|section| section_lines(section, width))
        .collect();
    let total = blocks.iter().map(Vec::len).sum::<usize>() + blocks.len() - 1;
    let tallest = blocks.iter().map(Vec::len).max().unwrap_or(1);
    let shortest = total.div_ceil(COLUMNS).max(tallest).min(body);
    let result = (shortest..=body)
        .map(|height| pack(&blocks, height))
        .find(|columns| columns.len() <= COLUMNS)
        .unwrap_or_else(|| pack(&blocks, body));
    trace!("columns: result={}", result.len());
    result
}

/// Fill columns in reading order without separating keys from their description.
///
/// Parameters: blocks - lines of each section; height - maximum rows per column.
/// Returns: the columns.
fn pack(blocks: &[Vec<String>], height: usize) -> Vec<Vec<String>> {
    trace!("pack: blocks={}, height={height}", blocks.len());
    let mut columns = Vec::new();
    let mut current: Vec<String> = Vec::new();
    for block in blocks {
        let mut rest = block.as_slice();
        if !current.is_empty() {
            if current.len() + 1 + rest.len() > height {
                columns.push(std::mem::take(&mut current));
            } else {
                current.push(String::new());
            }
        }
        while rest.len() > height {
            // Continuation lines are indented twice; cut before their first line.
            let cut = (2..=height)
                .rev()
                .find(|&row| !rest[row].starts_with("  "))
                .unwrap_or(1);
            let (head, tail) = rest.split_at(cut);
            columns.push(head.to_vec());
            rest = tail;
        }
        current.extend_from_slice(rest);
    }
    if !current.is_empty() {
        columns.push(current);
    }
    trace!("pack: columns={}", columns.len());
    columns
}

/// Format a section, joining keys and action on one line when they fit.
///
/// Parameters: section - hotkeys to format; width - column width.
/// Returns: the title followed by its entries.
fn section_lines(section: &Section, width: usize) -> Vec<String> {
    trace!("section_lines: title={}, width={width}", section.title);
    let mut lines = Vec::new();
    for (index, part) in wrap(&section.title, width - 2).iter().enumerate() {
        let marker = if index == 0 { "\u{258c}" } else { " " };
        lines.push(format!("{marker} {part}"));
    }
    for Entry(keys, action) in &section.entries {
        let keys = keys.trim();
        let combined = format!(" {keys}  {action}");
        if combined.chars().count() <= width {
            lines.push(combined);
            continue;
        }
        let key_lines = if keys.chars().count() <= width {
            vec![keys.to_owned()]
        } else {
            wrap(keys, width - 1)
        };
        for (index, part) in key_lines.iter().enumerate() {
            let indent = if index == 0 { " " } else { "  " };
            lines.push(format!("{indent}{part}"));
        }
        lines.extend(
            wrap(action, width - 3)
                .iter()
                .map(|part| format!("  {part}")),
        );
    }
    trace!("section_lines: lines={}", lines.len());
    lines
}

/// Join one page's columns into rows.
///
/// Parameters: columns - up to four columns.
/// Returns: rows without trailing spaces.
fn side_by_side(columns: &[Vec<String>]) -> Vec<String> {
    trace!("side_by_side: columns={}", columns.len());
    let height = columns.iter().map(Vec::len).max().unwrap_or(0);
    let widths = columns.iter().map(|column| {
        let longest = column.iter().map(|line| line.chars().count()).max();
        longest.unwrap_or(0) + COLUMN_GUTTER
    });
    let mut rows = vec![String::new(); height];
    for (column, width) in columns.iter().zip(widths) {
        for (index, row) in rows.iter_mut().enumerate() {
            let cell = column.get(index).map_or("", String::as_str);
            *row += &format!("{cell:<width$}");
        }
    }
    for row in &mut rows {
        row.truncate(row.trim_end().len());
    }
    trace!("side_by_side: rows={}", rows.len());
    rows
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build a catalog mixing short, wrapped and long-key entries.
    ///
    /// Parameters: none.
    /// Returns: six sections of nine entries.
    fn catalog() -> Vec<Section> {
        println!("parameters=none");
        let entry = |index: usize| {
            let keys = ["n", "Ctrl+Shift+R", "Ctrl+Backspace / Del (clone owner)"][index % 3];
            Entry(
                keys.into(),
                "describe this hotkey in words ".repeat(index % 4 + 1),
            )
        };
        let result = (0..6)
            .map(|index| Section {
                title: format!("SECTION {index}"),
                entries: (0..9).map(|row| entry(index + row)).collect(),
            })
            .collect();
        println!("{result:?}");
        result
    }

    /// Keep every entry's lines together, in order and within the page.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn columns_keep_entries_whole() {
        println!("parameters=none");
        let sections = catalog();
        for (body, width) in [(13, 21), (13, 37), (37, 21), (37, 37)] {
            let columns = columns(&sections, body, width);
            assert!(columns.iter().all(|column| column.len() <= body));
            let texts: Vec<_> = columns.iter().map(|column| column.join("\n")).collect();
            for section in &sections {
                for entry in &section.entries {
                    let alone = Section {
                        title: "X".into(),
                        entries: vec![entry.clone()],
                    };
                    let expected = section_lines(&alone, width)[1..].join("\n");
                    assert!(
                        texts.iter().any(|text| text.contains(&expected)),
                        "body={body}, width={width}, entry={entry:?}"
                    );
                }
            }
            let packed: Vec<_> = columns
                .concat()
                .into_iter()
                .filter(|line| !line.is_empty())
                .collect();
            let source: Vec<_> = sections
                .iter()
                .flat_map(|section| section_lines(section, width))
                .collect();
            assert_eq!(packed, source, "body={body}, width={width}");
        }
        println!("None");
    }

    /// Fill four columns before starting a page, and align each column.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn pages_fill_four_columns() {
        println!("parameters=none");
        let sections = catalog();
        let columns = columns(&sections, 13, 37);
        let pages = pages(&sections, 13, 37);
        assert!(columns.len() > COLUMNS);
        assert_eq!(pages.len(), columns.len().div_ceil(COLUMNS));
        let mut start = 0;
        for column in &columns[..COLUMNS] {
            let shown: String = pages[0][0]
                .chars()
                .skip(start)
                .take(column[0].chars().count())
                .collect();
            assert_eq!(shown, column[0]);
            start += COLUMN_GUTTER
                + column
                    .iter()
                    .map(|line| line.chars().count())
                    .max()
                    .unwrap();
        }
        println!("None");
    }
}
