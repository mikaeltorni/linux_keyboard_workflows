//! Decode X11 and console key tables without losing first-match ordering.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyString};
use std::collections::HashSet;

type Tables<'py> = (Bound<'py, PyDict>, Bound<'py, PyDict>);

/// Resolve a literal or named symbol in the active layout.
/// Parameters: py - interpreter for Unicode categories; token - symbol name; names - named symbols; ignored - empty symbols.
/// Returns: printable character or None.
#[pyfunction]
pub fn key_symbol(
    py: Python<'_>,
    token: &str,
    names: &Bound<'_, PyDict>,
    ignored: &Bound<'_, pyo3::types::PySet>,
) -> PyResult<Option<String>> {
    trace!("key_symbol: py=<interpreter> token=<layout> names=<layout> ignored=<layout>");
    let name = token.to_lowercase();
    let result = if token.is_empty() || ignored.contains(&name)? {
        None
    } else if token.chars().count() == 1
        && PyString::new(py, token)
            .call_method0("isprintable")?
            .is_truthy()?
    {
        Some(token.to_owned())
    } else {
        names
            .get_item(name)?
            .map(|value| {
                let mapped: String = value.extract()?;
                Ok::<_, PyErr>(if token.starts_with(char::is_uppercase) {
                    mapped.to_uppercase()
                } else {
                    mapped
                })
            })
            .transpose()?
    };
    trace!("key_symbol: result=<layout>");
    Ok(result)
}

/// Decode one table row and normalize X11 key numbering.
/// Parameters: line - one key assignment; x11 - whether codes use the X11 offset.
/// Returns: evdev code and up to two symbols, or None for malformed lines.
fn assignment(line: &str, x11: bool) -> Option<(i32, &str, Option<&str>)> {
    trace!("assignment: line=<layout> x11={x11}");
    let result = (|| {
        let mut fields = line.split_whitespace();
        if !fields.next()?.starts_with("keycode") {
            return None;
        }
        let number = fields.next()?.parse::<i32>().ok()?;
        if fields.next()? != "=" {
            return None;
        }
        let code = number.checked_sub(if x11 { 8 } else { 0 })?;
        Some((code, fields.next()?, fields.next()))
    })();
    trace!("assignment: result=<layout>");
    result
}

/// Collect first choices in input order for base, reverse and shifted lookup.
/// Parameters: py - interpreter; output - command output; x11 - source key numbering; codes - supported keys; names - symbol table; ignored - empty symbols.
/// Returns: the two ordered dictionaries or None for an empty table.
#[pyfunction]
pub fn parse_keymap<'py>(
    py: Python<'py>,
    output: &str,
    x11: bool,
    codes: HashSet<i32>,
    names: &Bound<'py, PyDict>,
    ignored: &Bound<'py, pyo3::types::PySet>,
) -> PyResult<Option<Tables<'py>>> {
    trace!("parse_keymap: py=<interpreter> output=<layout> x11={x11} codes=<layout> names=<layout> ignored=<layout>");
    let plain = PyDict::new(py);
    let reverse = PyDict::new(py);
    let normalized;
    let input = if x11 {
        output
    } else {
        normalized = output.replace('=', " = ");
        &normalized
    };
    for line in input.lines() {
        let Some((code, base, shifted)) =
            assignment(line, x11).filter(|(code, _, _)| codes.contains(code))
        else {
            continue;
        };
        for (symbol, shift) in [(Some(base), false), (shifted, true)] {
            let Some(token) = symbol else { continue };
            let Some(value) = key_symbol(py, token, names, ignored)? else {
                continue;
            };
            if !shift && !plain.contains(code)? {
                plain.set_item(code, &value)?;
            }
            if !reverse.contains(&value)? {
                reverse.set_item(value, (code, shift))?;
            }
        }
    }
    let result = (!reverse.is_empty()).then_some((plain, reverse));
    trace!("parse_keymap: result=<layout>");
    Ok(result)
}
