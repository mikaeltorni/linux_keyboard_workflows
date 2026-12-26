//! Translate evdev keys using the configured layout and the command editor defaults.

use keyboard_workflows::trace;
use pyo3::prelude::*;
use std::collections::HashMap;

type Stroke = (i32, bool);
type Base = HashMap<i32, String>;
type Reverse = HashMap<String, Stroke>;

/// evdev codes in alphabetical order, then digits starting at zero.
const LETTERS: [i32; 26] = [
    30, 48, 46, 32, 18, 33, 34, 35, 23, 36, 37, 38, 50, 49, 24, 25, 16, 19, 31, 20, 22, 47, 17, 45,
    21, 44,
];
const DIGITS: [i32; 10] = [11, 2, 3, 4, 5, 6, 7, 8, 9, 10];

/// Base and shifted characters on the Finnish and Swedish ISO layouts.
const NORDIC: &[(i32, char, Option<char>)] = &[
    (57, ' ', None),
    (53, '-', Some('_')),
    (52, '.', Some(':')),
    (51, ',', Some(';')),
    (39, 'ö', Some('Ö')),
    (40, 'ä', Some('Ä')),
    (26, 'å', Some('Å')),
    (41, '§', Some('±')),
    (43, '\'', Some('*')),
    (86, '<', Some('>')),
    (12, '+', Some('?')),
];

/// Read the primary X11 layout printed by localectl.
/// Parameters: output - localectl status text.
/// Returns: first lowercase layout, or None when missing.
#[pyfunction]
pub fn primary_layout(output: &str) -> Option<String> {
    trace!("primary_layout: output=<redacted>");
    let layout = output
        .lines()
        .find_map(|line| line.trim().strip_prefix("X11 Layout:"))
        .and_then(|value| value.trim().split(',').next())
        .filter(|name| !name.is_empty())
        .map(str::to_lowercase);
    trace!("primary_layout: result={layout:?}");
    layout
}

/// Build both directions of the Nordic keymap.
/// Parameters: none.
/// Returns: base characters by code and key strokes by character.
#[pyfunction]
pub fn nordic_keymap() -> (Base, Reverse) {
    trace!("nordic_keymap: parameters=none");
    let mut base = Base::new();
    let mut reverse = Reverse::new();
    for &(code, plain, shifted) in NORDIC {
        base.insert(code, plain.to_string());
        reverse.insert(plain.to_string(), (code, false));
        if let Some(symbol) = shifted {
            reverse.insert(symbol.to_string(), (code, true));
        }
    }
    for (code, symbol) in DIGITS.into_iter().zip("=!\"# %&/()".chars()) {
        // Shift+4 has no configured Nordic override.
        if symbol != ' ' {
            reverse.insert(symbol.to_string(), (code, true));
        }
    }
    trace!("nordic_keymap: result={base:?} {reverse:?}");
    (base, reverse)
}

/// Resolve ordinary letters, digits and punctuation before applying layout overrides.
/// Parameters: overrides - system base keys in layout order.
/// Returns: code-to-character table and key order for reverse lookup.
fn base_keys(overrides: Vec<(i32, String)>) -> (Base, Vec<i32>) {
    trace!("base_keys: overrides=<layout>");
    let mut keys = Base::new();
    let mut order = Vec::new();
    let codes = LETTERS
        .into_iter()
        .chain(DIGITS)
        .chain([57, 53, 12, 52, 51, 40, 41, 43]);
    let defaults = codes
        .zip("abcdefghijklmnopqrstuvwxyz0123456789 /-.,'`\\".chars())
        .map(|(code, symbol)| (code, symbol.to_string()));
    for (code, symbol) in defaults.chain(overrides) {
        if keys.insert(code, symbol).is_none() {
            order.push(code);
        }
    }
    trace!("base_keys: result=<layout> order={order:?}");
    (keys, order)
}

/// Hold all three lookups in native memory throughout a keyboard session.
#[pyclass(frozen)]
pub struct Translation {
    plain: Base,
    shifted: Base,
    reverse: Reverse,
}

#[pymethods]
impl Translation {
    /// Combine built-in typing defaults with detected key assignments.
    /// Parameters: base - system base keys; strokes - characters with their codes and shift flags.
    /// Returns: an immutable translation table.
    #[new]
    fn new(base: Vec<(i32, String)>, strokes: Vec<(String, Stroke)>) -> Self {
        trace!("Translation::new: base=<layout> strokes=<layout>");
        let (plain, order) = base_keys(base);
        let mut reverse: Reverse = order
            .iter()
            .map(|&code| (plain[&code].clone(), (code, false)))
            .collect();
        let mut shifted = Base::new();
        reverse.insert(";".into(), (39, false));
        reverse.insert("`".into(), (41, false));
        let codes = [12, 39, 41]
            .into_iter()
            .chain(DIGITS)
            .chain([53, 51, 52, 40, 43]);
        for (code, symbol) in codes.zip("_:~)!@#$%^&*(?<>\"|".chars()) {
            shifted.insert(code, symbol.to_string());
            reverse.insert(symbol.to_string(), (code, true));
        }
        for code in order {
            let symbol = &plain[&code];
            if !symbol.is_empty() && symbol.chars().all(char::is_alphabetic) {
                let upper = symbol.to_uppercase();
                shifted.insert(code, upper.clone());
                reverse.insert(upper, (code, true));
            }
        }
        for (symbol, (code, shift)) in strokes {
            if shift {
                shifted.insert(code, symbol.clone());
            }
            reverse.insert(symbol, (code, shift));
        }
        trace!("Translation::new: result=<translation table>");
        Self {
            plain,
            shifted,
            reverse,
        }
    }

    /// Look up an unshifted key on the input thread.
    /// Parameters: self - active layout; keycode - evdev code.
    /// Returns: base character or None.
    fn keycode_to_char(&self, keycode: i32) -> Option<&str> {
        self.plain.get(&keycode).map(String::as_str)
    }

    /// Look up a shifted key on the input thread.
    /// Parameters: self - active layout; keycode - evdev code.
    /// Returns: shifted character or None.
    fn keycode_to_shifted_char(&self, keycode: i32) -> Option<&str> {
        self.shifted.get(&keycode).map(String::as_str)
    }

    /// Find a typing stroke without logging the user's input.
    /// Parameters: self - active layout; character - character to emit.
    /// Returns: code and shift flag, or None.
    fn char_to_keycode(&self, character: &str) -> Option<Stroke> {
        self.reverse.get(character).copied()
    }
}
