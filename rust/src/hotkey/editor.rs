//! The text field shared by every hotkey screen that accepts typing.

use super::keys;
use crate::trace;

const NEWLINE: u32 = '\n' as u32;

/// Editable text and its insertion point.
///
/// Text is held as code points, because Python counts the cursor that way and
/// may hold unpaired surrogates that a Rust string cannot.
#[derive(Debug, Default)]
pub struct Editor {
    text: Vec<u32>,
    cursor: usize,
    multiline: bool,
}

/// Report whether Python's `str.isspace` accepts a code point.
///
/// Parameters: point - the code point.
/// Returns: true for whitespace, including the four ASCII separators.
fn is_space(point: u32) -> bool {
    trace!("editor::is_space: point=<redacted>");
    let result = (0x1c..=0x1f).contains(&point)
        || char::from_u32(point).is_some_and(char::is_whitespace);
    trace!("editor::is_space: result={result}");
    result
}

impl Editor {
    /// Create an empty editor.
    ///
    /// Parameters: multiline - whether Up, Down and the line keys work by line.
    /// Returns: the editor.
    pub fn new(multiline: bool) -> Self {
        trace!("Editor::new: multiline={multiline}");
        let result = Self { multiline, ..Self::default() };
        trace!("Editor::new: result=empty");
        result
    }

    /// Replace the text, keeping the cursor inside it.
    ///
    /// Parameters: self - the editor; text - the new code points.
    /// Returns: None.
    pub fn set_text(&mut self, text: Vec<u32>) {
        trace!("Editor::set_text: length={}", text.len());
        self.text = text;
        self.cursor = self.cursor.min(self.text.len());
        trace!("Editor::set_text: result=()");
    }

    /// Read the text.
    ///
    /// Parameters: self - the editor.
    /// Returns: its code points.
    pub fn text(&self) -> &[u32] {
        trace!("Editor::text: length={}", self.text.len());
        trace!("Editor::text: result=<redacted>");
        &self.text
    }

    /// Read the cursor.
    ///
    /// Parameters: self - the editor.
    /// Returns: the number of code points before it.
    pub fn cursor(&self) -> usize {
        trace!("Editor::cursor: self={}", self.cursor);
        trace!("Editor::cursor: result={}", self.cursor);
        self.cursor
    }

    /// Move the cursor, keeping it inside the text.
    ///
    /// Parameters: self - the editor; cursor - the wanted position.
    /// Returns: None.
    pub fn set_cursor(&mut self, cursor: usize) {
        trace!("Editor::set_cursor: cursor={cursor}");
        self.cursor = cursor.min(self.text.len());
        trace!("Editor::set_cursor: result=()");
    }

    /// Insert text at the cursor and step past it.
    ///
    /// Parameters: self - the editor; added - the code points.
    /// Returns: None.
    pub fn insert(&mut self, added: &[u32]) {
        trace!("Editor::insert: length={}", added.len());
        self.text.splice(self.cursor..self.cursor, added.iter().copied());
        self.cursor += added.len();
        trace!("Editor::insert: result=()");
    }

    /// Apply a movement or deletion key.
    ///
    /// Parameters: self - the editor; key - evdev code; ctrl - whether Ctrl is held.
    /// Returns: true when the key was used; false leaves it to the caller.
    pub fn key(&mut self, key: u16, ctrl: bool) -> bool {
        trace!("Editor::key: key={key} ctrl={ctrl}");
        let end = self.text.len();
        let (line_start, line_end) = if self.multiline {
            (self.line_start(), self.line_end())
        } else {
            (0, end)
        };
        let before = self.cursor.saturating_sub(1);
        let after = (self.cursor + 1).min(end);
        let result = match (key, ctrl) {
            (keys::UP, _) if self.multiline => self.move_up(),
            (keys::DOWN, _) if self.multiline => self.move_down(),
            (keys::LEFT, true) => self.go(self.word_left()),
            (keys::RIGHT, true) => self.go(self.word_right()),
            (keys::LEFT, false) | (keys::B, true) => self.go(before),
            (keys::RIGHT, false) | (keys::F, true) => self.go(after),
            (keys::HOME, true) => self.go(0),
            (keys::END, true) => self.go(end),
            (keys::HOME, false) | (keys::A, true) => self.go(line_start),
            (keys::END, false) | (keys::E, true) => self.go(line_end),
            (keys::BACKSPACE, true) | (keys::W, true) => self.delete(self.word_left(), self.cursor),
            (keys::DELETE, true) => self.delete(self.cursor, self.word_right()),
            (keys::BACKSPACE, false) | (keys::H, true) => self.delete(before, self.cursor),
            (keys::DELETE, false) | (keys::D, true) => self.delete(self.cursor, after),
            (keys::U, true) => self.delete(line_start, self.cursor),
            (keys::K, true) => self.delete(self.cursor, line_end),
            _ => false,
        };
        trace!("Editor::key: result={result}");
        result
    }

    /// Place the cursor for a movement key.
    ///
    /// Parameters: self - the editor; cursor - a position inside the text.
    /// Returns: true, because the key was used.
    fn go(&mut self, cursor: usize) -> bool {
        trace!("Editor::go: cursor={cursor}");
        self.cursor = cursor;
        trace!("Editor::go: result=true");
        true
    }

    /// Delete a range and leave the cursor at the cut.
    ///
    /// Parameters: self - the editor; start, stop - ordered positions inside the text.
    /// Returns: true, because the key was used.
    fn delete(&mut self, start: usize, stop: usize) -> bool {
        trace!("Editor::delete: start={start} stop={stop}");
        self.text.drain(start..stop);
        self.cursor = start;
        trace!("Editor::delete: result=true");
        true
    }

    /// Find the start of the word before the cursor.
    ///
    /// Parameters: self - the editor.
    /// Returns: its position.
    fn word_left(&self) -> usize {
        trace!("Editor::word_left: cursor={}", self.cursor);
        let head = &self.text[..self.cursor];
        let word = head.iter().rposition(|&point| !is_space(point)).map_or(0, |last| last + 1);
        let result = head[..word].iter().rposition(|&point| is_space(point)).map_or(0, |gap| gap + 1);
        trace!("Editor::word_left: result={result}");
        result
    }

    /// Find the end of the word after the cursor.
    ///
    /// Parameters: self - the editor.
    /// Returns: its position.
    fn word_right(&self) -> usize {
        trace!("Editor::word_right: cursor={}", self.cursor);
        let tail = &self.text[self.cursor..];
        let word = tail.iter().take_while(|&&point| is_space(point)).count();
        let length = tail[word..].iter().take_while(|&&point| !is_space(point)).count();
        let result = self.cursor + word + length;
        trace!("Editor::word_right: result={result}");
        result
    }

    /// Find the start of the cursor's line.
    ///
    /// Parameters: self - the editor.
    /// Returns: its position.
    fn line_start(&self) -> usize {
        trace!("Editor::line_start: cursor={}", self.cursor);
        let head = &self.text[..self.cursor];
        let result = head.iter().rposition(|&point| point == NEWLINE).map_or(0, |at| at + 1);
        trace!("Editor::line_start: result={result}");
        result
    }

    /// Find the end of the cursor's line.
    ///
    /// Parameters: self - the editor.
    /// Returns: the position of its newline, or the end of the text.
    fn line_end(&self) -> usize {
        trace!("Editor::line_end: cursor={}", self.cursor);
        let result = self.end_from(self.cursor);
        trace!("Editor::line_end: result={result}");
        result
    }

    /// Find the end of the line holding a position.
    ///
    /// Parameters: self - the editor; from - a position inside the text.
    /// Returns: the position of its newline, or the end of the text.
    fn end_from(&self, from: usize) -> usize {
        trace!("Editor::end_from: from={from}");
        let line = self.text[from..].iter().take_while(|&&point| point != NEWLINE).count();
        trace!("Editor::end_from: result={}", from + line);
        from + line
    }

    /// Move to the same column of the line above.
    ///
    /// Parameters: self - the editor.
    /// Returns: false on the first line.
    fn move_up(&mut self) -> bool {
        trace!("Editor::move_up: cursor={}", self.cursor);
        let start = self.line_start();
        let result = start > 0;
        if result {
            let column = self.cursor - start;
            self.cursor = start - 1;
            let above = self.line_start();
            self.cursor = (above + column).min(start - 1);
        }
        trace!("Editor::move_up: result={result}");
        result
    }

    /// Move to the same column of the line below.
    ///
    /// Parameters: self - the editor.
    /// Returns: false on the last line.
    fn move_down(&mut self) -> bool {
        trace!("Editor::move_down: cursor={}", self.cursor);
        let end = self.line_end();
        let result = end < self.text.len();
        if result {
            let column = self.cursor - self.line_start();
            self.cursor = (end + 1 + column).min(self.end_from(end + 1));
        }
        trace!("Editor::move_down: result={result}");
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Build an editor around text.
    ///
    /// Parameters: text - its content; cursor - its position; multiline - line keys.
    /// Returns: the editor.
    fn editor(text: &str, cursor: usize, multiline: bool) -> Editor {
        trace!("editor: text={text:?} cursor={cursor} multiline={multiline}");
        let mut result = Editor::new(multiline);
        result.insert(&text.chars().map(u32::from).collect::<Vec<_>>());
        result.set_cursor(cursor);
        trace!("editor: result={result:?}");
        result
    }

    /// Each key leaves the documented text and cursor.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn keys_edit_text() {
        trace!("keys_edit_text: parameters=none");
        let cases = [
            ("ab cd", 5, false, keys::LEFT, true, "ab cd", 3, true),
            ("ab cd", 0, false, keys::RIGHT, true, "ab cd", 2, true),
            ("ab cd ", 6, false, keys::W, true, "ab ", 3, true),
            ("ab cd", 2, false, keys::DELETE, true, "ab", 2, true),
            ("ab", 0, false, keys::BACKSPACE, false, "ab", 0, true),
            ("ab", 2, false, keys::DELETE, false, "ab", 2, true),
            ("åäö", 2, false, keys::H, true, "åö", 1, true),
            ("a\u{1c}b", 3, false, keys::LEFT, true, "a\u{1c}b", 2, true),
            ("a\nb", 3, false, keys::UP, false, "a\nb", 3, false),
            ("a\nb", 3, false, keys::U, true, "", 0, true),
            ("a\nb", 3, true, keys::U, true, "a\n", 2, true),
            ("abc\nd\nefg", 9, true, keys::UP, false, "abc\nd\nefg", 5, true),
            ("abc\nd\nefg", 3, true, keys::DOWN, false, "abc\nd\nefg", 5, true),
            ("abc\nd", 1, true, keys::UP, false, "abc\nd", 1, false),
            ("abc\nd", 5, true, keys::DOWN, false, "abc\nd", 5, false),
            ("\nab", 0, true, keys::DOWN, false, "\nab", 1, true),
            ("a\nbc", 4, true, keys::HOME, false, "a\nbc", 2, true),
            ("a\nbc", 4, true, keys::HOME, true, "a\nbc", 0, true),
            ("ab\nc", 0, true, keys::K, true, "\nc", 0, true),
            ("ab", 1, false, keys::A, false, "ab", 1, false),
        ];
        for (text, cursor, multiline, key, ctrl, wanted, position, used) in cases {
            let mut state = editor(text, cursor, multiline);
            let label = format!("{text:?} at {cursor}, key {key}, ctrl {ctrl}");
            assert_eq!(state.key(key, ctrl), used, "{label}");
            assert_eq!(state.text, editor(wanted, 0, false).text, "{label}");
            assert_eq!(state.cursor(), position, "{label}");
        }
        trace!("keys_edit_text: result=()");
    }

    /// The cursor always stays inside the text.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn cursor_is_clamped() {
        trace!("cursor_is_clamped: parameters=none");
        let mut state = editor("abc", 9, false);
        assert_eq!(state.cursor(), 3);
        state.set_text(vec![97]);
        assert_eq!(state.cursor(), 1);
        trace!("cursor_is_clamped: result=()");
    }
}
