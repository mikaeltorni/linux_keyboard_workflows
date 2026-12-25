//! Single-key color and corner editor for the terminal.

use super::deadline::CORNERS;
use super::Failure;
use crate::trace;
use std::io::{self, Read, Write};

/// Terminal in raw mode, restored when dropped.
struct RawTerminal(libc::termios);

impl RawTerminal {
    /// Switch standard input to raw mode.
    ///
    /// Parameters: none.
    /// Returns: the guard, or the terminal's error.
    fn enter() -> io::Result<Self> {
        trace!("RawTerminal::enter: parameters=none");
        // SAFETY: a zeroed termios is valid storage and is read only after tcgetattr succeeds.
        let previous = unsafe {
            let mut settings: libc::termios = std::mem::zeroed();
            if libc::tcgetattr(libc::STDIN_FILENO, &mut settings) != 0 {
                return Err(io::Error::last_os_error());
            }
            settings
        };
        let mut raw = previous;
        // SAFETY: both calls receive a valid termios for the open standard input.
        unsafe {
            libc::cfmakeraw(&mut raw);
            if libc::tcsetattr(libc::STDIN_FILENO, libc::TCSAFLUSH, &raw) != 0 {
                return Err(io::Error::last_os_error());
            }
        }
        trace!("RawTerminal::enter: result=RawTerminal");
        Ok(Self(previous))
    }
}

impl Drop for RawTerminal {
    /// Restore the saved terminal settings.
    ///
    /// Parameters: self - guard holding the settings.
    /// Returns: nothing.
    fn drop(&mut self) {
        trace!("RawTerminal::drop: self=RawTerminal");
        // SAFETY: the settings came from tcgetattr on the same descriptor.
        unsafe { libc::tcsetattr(libc::STDIN_FILENO, libc::TCSADRAIN, &self.0) };
        trace!("RawTerminal::drop: result=()");
    }
}

/// Let the user adjust a color and corner until Enter.
///
/// Parameters: rgb - starting color; corner - starting corner.
/// Returns: the chosen pair, Cancelled for Ctrl+C, or a terminal failure.
pub fn edit(rgb: [u8; 3], corner: &'static str) -> Result<([u8; 3], &'static str), Failure> {
    trace!("edit: rgb={rgb:?}, corner={corner}");
    println!("Press R/G/B to select a channel, ↑/↓ to adjust, → to cycle corner, Enter to save.");
    let result = RawTerminal::enter()
        .and_then(|_terminal| read_choices(rgb, corner))
        .map_err(|error| Failure::Operation(format!("could not use the terminal: {error}")))?;
    println!();
    trace!("edit: result={result:?}");
    result.ok_or(Failure::Cancelled)
}

/// Redraw the preview and apply keys.
///
/// Parameters: rgb - starting color; corner - starting corner.
/// Returns: the choice after Enter, None after Ctrl+C, or an input error.
fn read_choices(
    mut rgb: [u8; 3],
    corner: &'static str,
) -> io::Result<Option<([u8; 3], &'static str)>> {
    trace!("read_choices: rgb={rgb:?}, corner={corner}");
    let mut position = CORNERS.iter().position(|name| *name == corner).unwrap_or(0);
    let mut channel = 0;
    let mut input = io::stdin().lock();
    let result = loop {
        let [red, green, blue] = rgb;
        print!(
            "\r\x1b[2KDeadline overlay \x1b[48;2;{red};{green};{blue}m    \x1b[0m  \
             R={red:3} G={green:3} B={blue:3}  corner={}  selected={}",
            CORNERS[position],
            ["R", "G", "B"][channel],
        );
        io::stdout().flush()?;
        match read_byte(&mut input)? {
            b'\r' | b'\n' => break Some((rgb, CORNERS[position])),
            0x03 => break None,
            b'r' | b'R' => channel = 0,
            b'g' | b'G' => channel = 1,
            b'b' | b'B' => channel = 2,
            0x1b => match (read_byte(&mut input)?, read_byte(&mut input)?) {
                (b'[', b'A') => rgb[channel] = rgb[channel].saturating_add(1),
                (b'[', b'B') => rgb[channel] = rgb[channel].saturating_sub(1),
                (b'[', b'C') => position = (position + 1) % CORNERS.len(),
                _ => {}
            },
            _ => {}
        }
    };
    trace!("read_choices: result={result:?}");
    Ok(result)
}

/// Read one typed byte.
///
/// Parameters: input - terminal input.
/// Returns: the byte, or an error when the terminal closed.
fn read_byte(input: &mut impl Read) -> io::Result<u8> {
    trace!("read_byte: input=<terminal>");
    let mut byte = [0];
    input.read_exact(&mut byte)?;
    trace!("read_byte: byte={}", byte[0]);
    Ok(byte[0])
}
