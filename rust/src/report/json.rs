//! One-line JSON with a space after commas and colons, as Python writes it.

use crate::trace;
use serde::Serialize;
use serde_json::ser::Formatter;
use std::io::{Result, Write};

/// Spacing used by Python's `json.dumps`.
struct Spaced;

impl Formatter for Spaced {
    /// Separate list items.
    ///
    /// Parameters: self - the format; writer - output; first - whether this is the first item.
    /// Returns: unit, or the write error.
    fn begin_array_value<W: ?Sized + Write>(&mut self, writer: &mut W, first: bool) -> Result<()> {
        trace!("Spaced::begin_array_value: first={first}");
        writer.write_all(if first { b"" } else { b", " })?;
        trace!("Spaced::begin_array_value: result=()");
        Ok(())
    }

    /// Separate object fields.
    ///
    /// Parameters: self - the format; writer - output; first - whether this is the first field.
    /// Returns: unit, or the write error.
    fn begin_object_key<W: ?Sized + Write>(&mut self, writer: &mut W, first: bool) -> Result<()> {
        trace!("Spaced::begin_object_key: first={first}");
        writer.write_all(if first { b"" } else { b", " })?;
        trace!("Spaced::begin_object_key: result=()");
        Ok(())
    }

    /// Separate a field from its value.
    ///
    /// Parameters: self - the format; writer - output.
    /// Returns: unit, or the write error.
    fn begin_object_value<W: ?Sized + Write>(&mut self, writer: &mut W) -> Result<()> {
        trace!("Spaced::begin_object_value: self=Spaced");
        writer.write_all(b": ")?;
        trace!("Spaced::begin_object_value: result=()");
        Ok(())
    }
}

/// Write a report on one line.
///
/// Parameters: report - the data.
/// Returns: its JSON text.
pub fn line(report: &impl Serialize) -> String {
    trace!("json::line: report=<private>");
    let mut bytes = Vec::new();
    let mut output = serde_json::Serializer::with_formatter(&mut bytes, Spaced);
    report.serialize(&mut output).expect("reports contain only text, numbers and lists");
    trace!("json::line: bytes={}", bytes.len());
    String::from_utf8_lossy(&bytes).into_owned()
}
