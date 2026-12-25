//! Newline-separated commands sent by the Python service.

use crate::trace;
use std::io::{ErrorKind, Read};

const CHUNK: usize = 65_536;

/// One request from the service.
#[derive(Debug, PartialEq)]
pub enum Command {
    Update(String),
    Hide,
    Quit,
}

/// Splits a pipe into batches of complete lines.
pub struct Reader<R> {
    source: R,
    pending: Vec<u8>,
}

impl<R: Read> Reader<R> {
    /// Read commands from a pipe.
    ///
    /// Parameters: source - pipe to read.
    /// Returns: the reader.
    pub fn new(source: R) -> Self {
        trace!("Reader::new: source=pipe");
        let reader = Self {
            source,
            pending: Vec::new(),
        };
        trace!("Reader::new: pending=0");
        reader
    }

    /// Wait for the next complete lines.
    ///
    /// Parameters: self - reader.
    /// Returns: known commands without superseded updates, or None at the end.
    pub fn next_batch(&mut self) -> Option<Vec<Command>> {
        trace!("Reader::next_batch: pending={}", self.pending.len());
        let mut chunk = vec![0; CHUNK];
        let result = loop {
            let size = match self.source.read(&mut chunk) {
                Ok(0) => break None,
                Ok(size) => size,
                Err(error) if error.kind() == ErrorKind::Interrupted => continue,
                Err(_) => break None,
            };
            self.pending.extend_from_slice(&chunk[..size]);
            if let Some(end) = self.pending.iter().rposition(|byte| *byte == b'\n') {
                let rest = self.pending.split_off(end + 1);
                let lines = std::mem::replace(&mut self.pending, rest);
                break Some(parse(&String::from_utf8_lossy(&lines)));
            }
        };
        trace!(
            "Reader::next_batch: commands={:?}",
            result.as_ref().map(Vec::len)
        );
        result
    }
}

/// Parse complete lines, keeping only the newest of consecutive updates.
///
/// Parameters: lines - newline-terminated commands.
/// Returns: the commands to apply; unknown ones are ignored.
fn parse(lines: &str) -> Vec<Command> {
    trace!("parse: length={}", lines.len());
    let mut commands: Vec<Command> = Vec::new();
    for line in lines.lines() {
        let (name, argument) = line.split_once(' ').unwrap_or((line, ""));
        let command = match name {
            "UPDATE" => Command::Update(unescape(argument)),
            "HIDE" => Command::Hide,
            "QUIT" => Command::Quit,
            _ => continue,
        };
        let superseded = matches!(command, Command::Update(_))
            && matches!(commands.last(), Some(Command::Update(_)));
        if superseded {
            commands.pop();
        }
        commands.push(command);
    }
    trace!("parse: commands={}", commands.len());
    commands
}

/// Restore the newlines and backslashes of an escaped payload.
///
/// Parameters: text - payload from one line.
/// Returns: the original text.
fn unescape(text: &str) -> String {
    trace!("unescape: length={}", text.len());
    let mut result = String::with_capacity(text.len());
    let mut characters = text.chars().peekable();
    while let Some(character) = characters.next() {
        let replacement = match (character, characters.peek()) {
            ('\\', Some('n')) => Some('\n'),
            ('\\', Some('\\')) => Some('\\'),
            _ => None,
        };
        if replacement.is_some() {
            characters.next();
        }
        result.push(replacement.unwrap_or(character));
    }
    trace!("unescape: length={}", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::{Command, Reader};

    /// Decode escapes, drop superseded updates and ignore a partial last line.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn batches_commands() {
        println!("parameters=none");
        let input = "UPDATE old\nUPDATE a\\nb\\\\n\\x\\\nHIDE\nSHOW\nUPDATE last\nQUIT\nHID";
        let mut reader = Reader::new(input.as_bytes());
        let expected = vec![
            Command::Update("a\nb\\n\\x\\".into()),
            Command::Hide,
            Command::Update("last".into()),
            Command::Quit,
        ];
        assert_eq!(reader.next_batch(), Some(expected));
        assert_eq!(reader.next_batch(), None);
        println!("None");
    }
}
