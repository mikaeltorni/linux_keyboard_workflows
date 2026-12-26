//! Tracks where a reader is in a review, and which pages and files they have seen.

use crate::trace;
use std::collections::{BTreeMap, BTreeSet};

/// The parts of one file that decide its pages.
#[derive(Debug, Clone, Default)]
pub struct Layout {
    /// The diff line that each padded row came from, in rising order.
    pub owners: Vec<usize>,
    /// The diff lines that start a hunk, in rising order.
    pub hunks: Vec<usize>,
    /// How many diff lines the file has.
    pub lines: usize,
}

/// The rows of the open page and its place in the file.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Page {
    pub start: usize,
    pub end: usize,
    pub number: usize,
    pub count: usize,
}

/// A place saved by an earlier review.
#[derive(Debug, Clone, Default)]
pub struct Saved {
    pub path: Vec<u8>,
    pub line: usize,
    pub reviewed: BTreeSet<Vec<u8>>,
    pub visited: BTreeMap<Vec<u8>, BTreeSet<usize>>,
}

/// The reading position of one open review.
#[derive(Debug, Clone, Default)]
pub struct Reading {
    pub file: usize,
    pub line: usize,
    pub reviewed: BTreeSet<Vec<u8>>,
    pub visited: BTreeMap<Vec<u8>, BTreeSet<usize>>,
    /// The page last opened, which a long wrapped line needs because it spans several pages.
    opened: Option<(Vec<u8>, usize, usize)>,
}

impl Layout {
    /// Count the pages of the file.
    ///
    /// Parameters: size - rows on a page, at least one.
    /// Returns: the count, never zero.
    pub fn pages(&self, size: usize) -> usize {
        // Called for every key press, so it does not print.
        self.owners.len().div_ceil(size.max(1)).max(1)
    }

    /// Find the line to select when a page opens.
    ///
    /// Parameters: page - page number from zero; size - rows on a page.
    /// Returns: the first line that starts on the page, or the line that fills it.
    fn line_at(&self, page: usize, size: usize) -> usize {
        // Called for every key press, so it does not print.
        let Some(last) = self.owners.len().checked_sub(1) else {
            return 0;
        };
        let start = page.saturating_mul(size).min(last);
        let line = self.owners[start];
        if start > 0 && self.owners[start - 1] == line {
            let next = self.owners.partition_point(|owner| *owner <= line);
            if next < (start + size).min(self.owners.len()) {
                return self.owners[next];
            }
        }
        line
    }

    /// Find the page that shows a line.
    ///
    /// Parameters: line - selected line; size - rows on a page; opened - page opened for this line.
    /// Returns: the page number from zero.
    fn page_of(&self, line: usize, size: usize, opened: Option<usize>) -> usize {
        // Called for every key press, so it does not print.
        if let Some(page) = opened {
            if self.owners.get(page.saturating_mul(size)) == Some(&line) {
                return page;
            }
        }
        let row = self.owners.partition_point(|owner| *owner < line);
        (row / size).min(self.pages(size) - 1)
    }
}

impl Reading {
    /// Forget every page and file read, keeping the selection that is still on screen.
    ///
    /// Parameters: none.
    /// Returns: none.
    pub fn clear(&mut self) {
        trace!("Reading::clear: parameters=none");
        self.reviewed.clear();
        self.visited.clear();
        trace!("Reading::clear: result=()");
    }

    /// Select a file from its first line.
    ///
    /// Parameters: file - file number from zero.
    /// Returns: none.
    pub fn select(&mut self, file: usize) {
        trace!("Reading::select: file={file}");
        self.file = file;
        self.line = 0;
        trace!("Reading::select: result=()");
    }

    /// Measure the open page of a file.
    ///
    /// Parameters: path - file name; layout - its rows; size - rows on a page.
    /// Returns: the page.
    pub fn page(&self, path: &[u8], layout: &Layout, size: usize) -> Page {
        // Called for every key press, so it does not print.
        let size = size.max(1);
        let opened = self
            .opened
            .as_ref()
            .filter(|(name, line, _)| name == path && *line == self.line)
            .map(|(_, _, page)| *page);
        let number = layout.page_of(self.line, size, opened);
        let start = number * size;
        Page {
            start,
            end: (start + size).min(layout.owners.len()),
            number,
            count: layout.pages(size),
        }
    }

    /// Open a page and select its first line.
    ///
    /// Parameters: path - file name; layout - its rows; page - number from zero; size - rows on a page.
    /// Returns: none.
    pub fn open_page(&mut self, path: &[u8], layout: &Layout, page: usize, size: usize) {
        // Called for every key press, so it does not print.
        self.line = layout.line_at(page, size.max(1));
        self.opened = Some((path.to_vec(), self.line, page));
    }

    /// Open the next or previous page, stopping at the ends of the file.
    ///
    /// Parameters: path - file name; layout - its rows; forward - direction; size - rows on a page.
    /// Returns: none.
    pub fn turn_page(&mut self, path: &[u8], layout: &Layout, forward: bool, size: usize) {
        // Called for every key press, so it does not print.
        let page = self.page(path, layout, size);
        let target = if forward {
            (page.number + 1).min(page.count - 1)
        } else {
            page.number.saturating_sub(1)
        };
        self.open_page(path, layout, target, size);
    }

    /// Move the selection by lines, stopping at the ends of the file.
    ///
    /// Parameters: layout - rows of the file; offset - lines to move, negative for up.
    /// Returns: none.
    pub fn move_line(&mut self, layout: &Layout, offset: isize) {
        // Called for every key press, so it does not print.
        let moved = self.line.saturating_add_signed(offset);
        self.line = if offset > 0 {
            moved.min(layout.lines.saturating_sub(1))
        } else {
            moved
        };
    }

    /// Select the next or previous hunk, or the outermost one when none is left.
    ///
    /// Parameters: layout - rows of the file; forward - direction.
    /// Returns: none.
    pub fn jump_hunk(&mut self, layout: &Layout, forward: bool) {
        // Called for every key press, so it does not print.
        let hunks = &layout.hunks;
        let found = if forward {
            hunks.iter().find(|line| **line > self.line).or(hunks.last())
        } else {
            hunks.iter().rfind(|line| **line < self.line).or(hunks.first())
        };
        self.line = found.copied().unwrap_or(self.line);
    }

    /// Record that the open page was displayed.
    ///
    /// Parameters: path - file name; layout - its rows; size - rows on a page.
    /// Returns: none.
    pub fn mark(&mut self, path: &[u8], layout: &Layout, size: usize) {
        // Called for every key press, so it does not print.
        let page = self.page(path, layout, size).number;
        match self.visited.get_mut(path) {
            Some(pages) => {
                pages.insert(page);
            }
            None => {
                self.visited.insert(path.to_vec(), BTreeSet::from([page]));
            }
        }
    }

    /// Find the first page that was not displayed.
    ///
    /// Parameters: path - file name; layout - its rows; size - rows on a page.
    /// Returns: the page number, or none when the whole file was seen.
    pub fn unseen(&self, path: &[u8], layout: &Layout, size: usize) -> Option<usize> {
        // Called for every key press, so it does not print.
        let seen = self.visited.get(path);
        (0..layout.pages(size)).find(|page| !seen.is_some_and(|pages| pages.contains(page)))
    }

    /// Return to a saved place, dropping pages and files that no longer exist.
    ///
    /// Parameters: saved - earlier place; files - name and rows of each current file; size - rows on a page.
    /// Returns: none.
    pub fn restore(&mut self, saved: Saved, files: &[(Vec<u8>, &Layout)], size: usize) {
        trace!("Reading::restore: files={} size={size}", files.len());
        self.visited.clear();
        for (path, layout) in files {
            let count = layout.pages(size);
            if let Some(pages) = saved.visited.get(path) {
                let kept = pages.iter().copied().filter(|page| *page < count);
                self.visited.insert(path.clone(), kept.collect());
            } else if saved.reviewed.contains(path) {
                self.visited.insert(path.clone(), (0..count).collect());
            }
        }
        if let Some(index) = files.iter().position(|(path, _)| *path == saved.path) {
            self.file = index;
            self.line = saved.line.min(files[index].1.lines.saturating_sub(1));
        }
        self.reviewed = saved.reviewed;
        trace!("Reading::restore: result=()");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build a file from the number of rows each line takes.
    ///
    /// Parameters: heights - rows for each line; hunks - lines that start a hunk.
    /// Returns: the layout.
    fn layout(heights: &[usize], hunks: &[usize]) -> Layout {
        trace!("layout: heights={heights:?} hunks={hunks:?}");
        let owners = heights.iter().enumerate();
        let result = Layout {
            owners: owners.flat_map(|(line, rows)| vec![line; *rows]).collect(),
            hunks: hunks.to_vec(),
            lines: heights.len(),
        };
        trace!("layout: result={result:?}");
        result
    }

    /// A line longer than a page is still read page by page, both ways.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn turns_pages_inside_one_long_line() {
        trace!("turns_pages_inside_one_long_line: parameters=none");
        let file = layout(&[1, 25, 1], &[]);
        let mut reading = Reading::default();
        let mut seen = vec![];
        for _ in 0..3 {
            reading.mark(b"a", &file, 10);
            seen.push(reading.page(b"a", &file, 10).number);
            reading.turn_page(b"a", &file, true, 10);
        }
        assert_eq!(seen, [0, 1, 2]);
        assert_eq!(reading.unseen(b"a", &file, 10), None);
        reading.turn_page(b"a", &file, false, 10);
        assert_eq!(reading.page(b"a", &file, 10).number, 1);
        trace!("turns_pages_inside_one_long_line: result=()");
    }

    /// Moves stop at both ends, also in a file without lines.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn stops_at_the_ends() {
        trace!("stops_at_the_ends: parameters=none");
        let (file, empty) = (layout(&[1; 25], &[0, 12]), Layout::default());
        let mut reading = Reading::default();
        reading.move_line(&file, 100);
        assert_eq!(reading.line, 24);
        let page = Page { start: 20, end: 25, number: 2, count: 3 };
        assert_eq!(reading.page(b"a", &file, 10), page);
        reading.jump_hunk(&file, true);
        assert_eq!(reading.line, 12);
        reading.jump_hunk(&file, false);
        reading.jump_hunk(&file, false);
        reading.move_line(&file, -1);
        assert_eq!(reading.line, 0);
        reading.move_line(&empty, 1);
        reading.turn_page(b"b", &empty, true, 10);
        assert_eq!((reading.line, empty.pages(10)), (0, 1));
        trace!("stops_at_the_ends: result=()");
    }

    /// A restored review keeps only pages that exist, and never adds an approval.
    ///
    /// Parameters: none.
    /// Returns: none.
    #[test]
    fn restores_only_what_still_exists() {
        trace!("restores_only_what_still_exists: parameters=none");
        let file = layout(&[1; 15], &[]);
        let names: [&[u8]; 3] = [b"seen", b"done\xff", b"new"];
        let files: Vec<_> = names.iter().map(|name| (name.to_vec(), &file)).collect();
        let saved = Saved {
            path: b"done\xff".to_vec(),
            line: 99,
            reviewed: BTreeSet::from([b"done\xff".to_vec()]),
            visited: BTreeMap::from([(b"seen".to_vec(), BTreeSet::from([1, 7]))]),
        };
        let mut reading = Reading::default();
        reading.restore(saved, &files, 10);
        assert_eq!((reading.file, reading.line), (1, 14));
        assert_eq!(reading.unseen(b"seen", &file, 10), Some(0));
        assert_eq!(reading.unseen(b"done\xff", &file, 10), None);
        assert_eq!(reading.unseen(b"new", &file, 10), Some(0));
        assert_eq!(reading.reviewed.len(), 1);
        trace!("restores_only_what_still_exists: result=()");
    }
}
