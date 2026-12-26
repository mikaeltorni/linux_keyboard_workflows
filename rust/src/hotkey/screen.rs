//! The browse list on screen: its sections, cursor and revealed rows.
//!
//! Python owns the `Screen` memory and reads its fields without a call. The
//! rules that move the cursor live here and run once per key press.

use crate::trace;

/// How many sections the active list has.
const SECTIONS: usize = 4;

/// One browse list. The layout is shared with `src/hotkey/screen.py`.
#[derive(Debug)]
#[repr(C)]
pub struct Screen {
    /// Highlighted row.
    pub cursor: i64,
    /// Rows shown so far; a paginated list grows by one page at a time.
    pub revealed: i64,
    /// Row where a Shift selection began, or -1.
    pub anchor: i64,
    /// Rows in the list.
    pub total: i64,
    /// Rows added by each reveal.
    pub page: i64,
    /// Nonzero when the list starts with one page.
    pub paginated: i64,
    /// Rows in the in-progress, scheduled, todo and blocked sections.
    pub sizes: [i64; SECTIONS],
    /// Rows in the order the arrow keys visit them, or null for top to bottom.
    pub order: *const i64,
    /// Number of rows in `order`.
    pub order_length: usize,
}

/// The section holding scheduled notes, which cannot be multi-selected.
const SCHEDULED: usize = 1;

impl Screen {
    /// List the rows in the order the arrow keys visit them.
    ///
    /// Parameters: self - the screen.
    /// Returns: the rows.
    fn rows(&self) -> Vec<i64> {
        trace!("Screen::rows: self={self:?}");
        let result = if self.order.is_null() {
            (0..self.total).collect()
        } else {
            // SAFETY: Python keeps the array alive while the screen names it.
            unsafe { std::slice::from_raw_parts(self.order, self.order_length) }.to_vec()
        };
        trace!("Screen::rows: result={}", result.len());
        result
    }

    /// Find the section holding a row. A row past the end counts as the last.
    ///
    /// Parameters: self - the screen; row - the row.
    /// Returns: the section and the row's offset inside it.
    pub fn locate(&self, row: i64) -> (usize, i64) {
        trace!("Screen::locate: row={row}");
        let mut start = 0;
        let mut result = (SECTIONS - 1, 0);
        for (section, size) in self.sizes.iter().enumerate() {
            result = (section, row - start);
            if row < start + size {
                break;
            }
            start += size;
        }
        trace!("Screen::locate: result={result:?}");
        result
    }

    /// Move down one step to a row, revealing a page when it is hidden.
    ///
    /// Parameters: self - the screen; row - the wanted row.
    /// Returns: None.
    fn reveal(&mut self, row: i64) {
        trace!("Screen::reveal: row={row}");
        if row >= self.revealed && self.revealed < self.total {
            self.revealed = self.total.min(self.revealed + self.page);
        }
        self.cursor = row.min(self.total - 1).min((self.revealed - 1).max(0));
        trace!("Screen::reveal: result=()");
    }

    /// Move the cursor by rows.
    ///
    /// A single step wraps at both ends. A jump stops there instead.
    ///
    /// Parameters: self - the screen; steps - rows to move, negative for up;
    /// wrap - whether to wrap.
    /// Returns: true when at least one step was taken.
    pub fn step(&mut self, steps: i64, wrap: bool) -> bool {
        trace!("Screen::step: steps={steps} wrap={wrap}");
        let rows = self.rows();
        let mut moved = false;
        for _ in 0..steps.abs() {
            let (Some(&first), Some(&last)) = (rows.first(), rows.last()) else {
                break;
            };
            let position = position(&rows, self.cursor).unwrap_or(0);
            let at_end = position + 1 >= rows.len();
            if steps < 0 {
                if position > 0 {
                    self.cursor = rows[position - 1];
                } else if wrap {
                    self.cursor = last;
                    self.revealed = self.total;
                } else {
                    break;
                }
            } else if !at_end || self.revealed < self.total {
                self.reveal(rows[(position + 1).min(rows.len() - 1)]);
            } else if wrap {
                self.cursor = first;
                self.revealed = match self.paginated {
                    0 => self.total,
                    _ => self.page.min(self.total),
                };
            } else {
                break;
            }
            moved = true;
        }
        trace!("Screen::step: result={moved}");
        moved
    }

    /// Jump to the edge of the cursor's section, or of the next one when the
    /// cursor is already there.
    ///
    /// Parameters: self - the screen; up - whether to move up.
    /// Returns: None.
    pub fn section_edge(&mut self, up: bool) {
        trace!("Screen::section_edge: up={up}");
        let mut rows = self.rows();
        let at = position(&rows, self.cursor).unwrap_or(0);
        // Searching from the far end finds the last row of a section.
        let at = if up || rows.is_empty() {
            at
        } else {
            rows.reverse();
            rows.len() - 1 - at
        };
        let sections: Vec<usize> = rows.iter().map(|&row| self.locate(row).0).collect();
        let edge = |of: usize| sections.iter().position(|&section| section == sections[of]);
        let target = match at {
            _ if rows.is_empty() => None,
            _ if edge(at) < Some(at) => edge(at),
            0 => None,
            _ => edge(at - 1),
        };
        if let Some(row) = target.map(|target| rows[target]) {
            if row >= self.revealed {
                self.revealed = self.total.min(row + 1);
            }
            self.cursor = row;
        }
        trace!("Screen::section_edge: result=()");
    }

    /// Grow or shrink the Shift selection by one row, without wrapping.
    ///
    /// Parameters: self - the screen; up - whether to move up.
    /// Returns: the selected rows, or nothing when the cursor cannot select.
    pub fn select(&mut self, up: bool) -> Option<Vec<i64>> {
        trace!("Screen::select: up={up}");
        let mut rows = self.rows();
        rows.retain(|&row| self.locate(row).0 != SCHEDULED);
        let mut result = None;
        if !rows.is_empty() && self.locate(self.cursor).0 != SCHEDULED {
            if self.anchor < 0 {
                self.anchor = self.cursor.min(self.total - 1);
            }
            if let Some(at) = position(&rows, self.cursor) {
                if up {
                    self.cursor = rows[at.saturating_sub(1)];
                } else if at + 1 < rows.len() {
                    self.reveal(rows[at + 1]);
                }
                let start = position(&rows, self.anchor.min(self.total - 1)).unwrap_or(0);
                let end = position(&rows, self.cursor).unwrap_or(start);
                result = Some(rows[start.min(end)..=start.max(end)].to_vec());
            }
        }
        trace!("Screen::select: result={result:?}");
        result
    }

    /// Put the cursor back on a row of a section after the list changed.
    ///
    /// Parameters: self - the screen; section - the section; offset - the row
    /// inside it.
    /// Returns: None.
    pub fn keep(&mut self, section: usize, offset: i64) {
        trace!("Screen::keep: section={section} offset={offset}");
        if let Some(&size) = self.sizes.get(section) {
            self.cursor = if size > 0 {
                self.sizes[..section].iter().sum::<i64>() + offset.min(size - 1)
            } else {
                // The section emptied, so use the nearest remaining row.
                self.cursor.min(self.total - 1).max(0)
            };
            self.revealed = self.revealed.max(self.total.min(self.cursor + 1));
        }
        trace!("Screen::keep: result=()");
    }

    /// Choose the rows that fit on the monitor, with the cursor near the middle.
    ///
    /// Parameters: self - the screen; budget - rows that fit.
    /// Returns: the first row and the row after the last.
    pub fn viewport(&self, budget: i64) -> (i64, i64) {
        trace!("Screen::viewport: budget={budget}");
        let window = self.revealed.min(budget.max(1));
        let result = if window <= 0 {
            (0, 0)
        } else {
            let start = (self.cursor - window / 2).min(self.revealed - window).max(0);
            (start, start + window)
        };
        trace!("Screen::viewport: result={result:?}");
        result
    }
}

/// Find a row in a navigation order.
///
/// Parameters: rows - the order; row - the wanted row.
/// Returns: its position, or nothing when it is absent.
fn position(rows: &[i64], row: i64) -> Option<usize> {
    trace!("position: rows={} row={row}", rows.len());
    let result = rows.iter().position(|&other| other == row);
    trace!("position: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build a paginated screen with pages of three rows.
    ///
    /// Parameters: sizes - rows in each section; cursor - the cursor.
    /// Returns: the screen.
    fn screen(sizes: [i64; SECTIONS], cursor: i64) -> Screen {
        trace!("screen: sizes={sizes:?} cursor={cursor}");
        let total = sizes.iter().sum();
        let result = Screen {
            cursor,
            revealed: total,
            anchor: -1,
            total,
            page: 3,
            paginated: 1,
            sizes,
            order: std::ptr::null(),
            order_length: 0,
        };
        trace!("screen: result={result:?}");
        result
    }

    /// Steps wrap and reveal pages; jumps stop at the edge.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn steps() {
        trace!("steps: parameters=none");
        let mut list = screen([0, 0, 5, 0], 0);
        assert!(list.step(-1, true));
        assert_eq!((list.cursor, list.revealed), (4, 5));
        assert!(!list.step(5, false));
        assert!(list.step(1, true));
        assert_eq!((list.cursor, list.revealed), (0, 3));
        assert!(!list.step(-5, false));
        assert!(list.step(3, false));
        assert_eq!((list.cursor, list.revealed), (3, 5));
        assert!(!screen([0; SECTIONS], 0).step(1, true));
        trace!("steps: result=()");
    }

    /// Navigation follows a custom order.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn follows_order() {
        trace!("follows_order: parameters=none");
        let order = [2, 0, 1];
        let mut list = screen([0, 0, 3, 0], 2);
        (list.order, list.order_length) = (order.as_ptr(), order.len());
        list.step(1, true);
        assert_eq!(list.cursor, 0);
        list.step(-1, true);
        assert_eq!(list.cursor, 2);
        trace!("follows_order: result=()");
    }

    /// Section jumps visit each edge in turn.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn section_edges() {
        trace!("section_edges: parameters=none");
        let mut list = screen([2, 0, 3, 2], 1);
        for (up, wanted) in [
            (true, 0),
            (true, 0),
            (false, 1),
            (false, 4),
            (false, 6),
            (false, 6),
            (true, 5),
            (true, 2),
        ] {
            list.section_edge(up);
            assert_eq!(list.cursor, wanted);
        }
        screen([0; SECTIONS], 0).section_edge(false);
        trace!("section_edges: result=()");
    }

    /// A Shift selection skips scheduled rows and shrinks when reversed.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn selects_range() {
        trace!("selects_range: parameters=none");
        let mut list = screen([2, 1, 2, 0], 1);
        assert_eq!(list.select(false), Some(vec![1, 3]));
        assert_eq!(list.select(false), Some(vec![1, 3, 4]));
        assert_eq!(list.select(true), Some(vec![1, 3]));
        assert_eq!(list.anchor, 1);
        assert_eq!(screen([2, 1, 2, 0], 2).select(true), None);
        trace!("selects_range: result=()");
    }

    /// Rows map to sections, and the cursor survives a section emptying.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn locates_and_keeps() {
        trace!("locates_and_keeps: parameters=none");
        let mut list = screen([1, 0, 2, 0], 0);
        assert_eq!(list.locate(-1), (0, -1));
        assert_eq!(list.locate(2), (2, 1));
        assert_eq!(list.locate(3), (3, 0));
        list.keep(2, 9);
        assert_eq!(list.cursor, 2);
        list.cursor = 8;
        list.keep(3, 0);
        assert_eq!(list.cursor, 2);
        assert_eq!(list.viewport(2), (1, 3));
        trace!("locates_and_keeps: result=()");
    }
}
