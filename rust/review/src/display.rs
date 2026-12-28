//! Parse notes display markers without splitting Unicode scalar values.
mod format;
mod geometry;
mod helper;
mod overlay;
mod placement;
use keyboard_workflows::trace;
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyInt},
};
type Obj<'a> = Bound<'a, PyAny>;
type Segment = (String, String, String);
type Tag = (String, String, String, bool);

/// Split the first complete age pad, using Python's integer grammar.
/// Parameters: line - encoded row; start - opening delimiter; end - closing delimiter; py - interpreter.
/// Returns: row halves, nonnegative spaces and pixel adjustment, or the unchanged row and sentinel.
#[pyfunction]
fn split_age_pad<'py>(
    py: Python<'py>,
    line: &str,
    start: &str,
    end: &str,
) -> PyResult<(String, String, Obj<'py>, Obj<'py>)> {
    trace!("py=<interpreter> line=<private> start={start} end={end}");
    let int = py.get_type::<PyInt>();
    let mut result = (
        line.to_owned(),
        String::new(),
        int.call1((-1,))?,
        int.call0()?,
    );
    if let Some((head, body)) = line.split_once(start) {
        if let Some((payload, tail)) = body.split_once(end) {
            if let Some((spaces, extra)) = payload.split_once(',') {
                if let (Ok(count), Ok(px)) = (int.call1((spaces,)), int.call1((extra,))) {
                    result = (
                        head.into(),
                        tail.into(),
                        if count.lt(0)? { int.call0()? } else { count },
                        px,
                    );
                }
            }
        }
    }
    trace!("result=<private>");
    Ok(result)
}

/// Remove only a complete trailing age or history timestamp.
/// Parameters: line - encoded row; start - opening delimiter; end - closing delimiter.
/// Returns: body and optional suffix text.
#[pyfunction]
fn split_display_suffix(line: &str, start: &str, end: &str) -> (String, String) {
    trace!("line=<private> start={start} end={end}");
    let (body, value) = line
        .strip_suffix(end)
        .and_then(|s| s.rsplit_once(start))
        .unwrap_or((line, ""));
    trace!("result=<private>");
    (body.into(), value.into())
}

/// Number rows that a bank of hotkeys can reach.
/// Parameters: index - zero-based position; banks - bank count; size - slots per bank.
/// Returns: one-based display label or an empty string.
#[pyfunction]
fn slot_display_number(index: &Obj, banks: &Obj, size: &Obj) -> PyResult<String> {
    trace!("index={index} banks={banks} size={size}");
    let result = if index.lt(0)? || index.ge(banks.mul(size)?)? {
        String::new()
    } else {
        index.add(1)?.to_string()
    };
    trace!("result={result}");
    Ok(result)
}

/// Retain project markers when separating packed completion entries.
/// Parameters: line - packed row; marker - project delimiter.
/// Returns: footer segments in display order.
#[pyfunction]
fn split_completion_footer_segments(line: &str, marker: &str) -> Vec<String> {
    trace!("line=<private> marker={marker}");
    let sep = format!("  {marker}");
    let result = line
        .split(&sep)
        .enumerate()
        .map(|(i, s)| {
            if i == 0 {
                s.into()
            } else {
                format!("{marker}{s}")
            }
        })
        .collect();
    trace!("result=<private>");
    result
}

/// Take an exact number of Unicode characters for a color field.
/// Parameters: text - input following the marker; width - field length.
/// Returns: color field and remainder when complete.
fn color_field(text: &str, width: usize) -> Option<(&str, &str)> {
    trace!("text=<private> width={width}");
    let mut chars = text.chars();
    let result = if width == 0 || chars.nth(width - 1).is_some() {
        let rest = chars.as_str();
        Some((&text[..text.len() - rest.len()], rest))
    } else {
        None
    };
    trace!("result=<private>");
    result
}

/// Ask the active display facade to validate a color token.
/// Parameters: f - display facade; code - color field.
/// Returns: whether the facade accepts this field.
fn valid_color(f: &Obj, code: &str) -> PyResult<bool> {
    trace!("f=<display> code=<private>");
    let valid = f
        .getattr("_HEX_RE")?
        .call_method1("match", (code,))?
        .is_truthy()?;
    trace!("result={valid}");
    Ok(valid)
}

/// Read a project prefix, preserving missing or incomplete labels.
/// Parameters: body - text following marker; width - color length; delimiter - label separator.
/// Returns: color, label and remaining text if a color field exists.
fn project<'a>(
    body: &'a str,
    width: usize,
    delimiter: &str,
) -> Option<(&'a str, &'a str, &'a str)> {
    trace!("body=<private> width={width} delimiter={delimiter}");
    let result = color_field(body, width).map(|(code, rest)| {
        let (label, tail) = rest
            .strip_prefix(delimiter)
            .and_then(|s| s.split_once(delimiter))
            .unwrap_or(("", rest));
        (code, label, tail)
    });
    trace!("result=<private>");
    result
}

/// Split a leading project decoration without validating its color.
/// Parameters: f - display facade; line - encoded row.
/// Returns: color, label and remainder.
#[pyfunction]
fn split_project_marker(f: &Obj, line: &str) -> PyResult<Segment> {
    trace!("f=<display> line=<private>");
    let marker = f.getattr("PROJECT_ROW_MARKER")?.extract::<char>()?;
    let mut result = ("", "", line);
    if let Some(body) = line.strip_prefix(marker) {
        let width = f.getattr("_PROJECT_HEX_LEN")?.extract()?;
        let delimiter = f.getattr("PROJECT_LABEL_MARKER")?.extract::<String>()?;
        result = project(body, width, &delimiter).unwrap_or(result);
    }
    trace!("result=<private>");
    Ok((result.0.into(), result.1.into(), result.2.into()))
}

/// Extract labeled project tokens from inline text.
/// Parameters: f - display facade; line - encoded row.
/// Returns: body with numbered placeholders and ordered project records.
#[pyfunction]
fn split_inline_project_segments(f: &Obj, line: &str) -> PyResult<(String, Vec<Segment>)> {
    trace!("f=<display> line=<private>");
    let marker = f.getattr("PROJECT_ROW_MARKER")?.extract::<char>()?;
    let mut segments = Vec::new();
    let mut text = String::new();
    let mut rest = line;
    while let Some((before, body)) = rest.split_once(marker) {
        text.push_str(before);
        let width = f.getattr("_PROJECT_HEX_LEN")?.extract()?;
        let delimiter = f.getattr("PROJECT_LABEL_MARKER")?.extract::<String>()?;
        if let Some((code, label, tail)) = project(body, width, &delimiter) {
            if valid_color(f, code)? {
                let key = format!("\0PROJ{}\0", segments.len());
                text.push_str(&key);
                segments.push((key, code.into(), label.into()));
                rest = tail;
                continue;
            }
        }
        text.push(marker);
        rest = body;
    }
    text.push_str(rest);
    trace!("result=<private>");
    Ok((text, segments))
}

/// Extract tags and agent badges while keeping malformed markers intact.
/// Parameters: f - display facade; line - encoded row.
/// Returns: body with numbered placeholders and tag records including the badge flag.
#[pyfunction]
fn split_tag_segments(f: &Obj, line: &str) -> PyResult<(String, Vec<Tag>)> {
    trace!("f=<display> line=<private>");
    let tag = f.getattr("TAG_ROW_MARKER")?.extract::<char>()?;
    let badge = f.getattr("AGENT_BADGE_MARKER")?.extract::<char>()?;
    let mut rest = line;
    let mut text = String::new();
    let mut tags = Vec::new();
    while let Some(i) = rest.find([tag, badge]) {
        text.push_str(&rest[..i]);
        let mut chars = rest[i..].chars();
        let marker = chars.next().unwrap();
        rest = chars.as_str();
        if let Some((code, body)) = color_field(rest, 6) {
            if valid_color(f, code)? {
                let end = f.getattr("TAG_NAME_TERMINATOR")?.extract::<char>()?;
                if let Some((name, tail)) = body.split_once(end) {
                    let key = format!("\0TAG{}\0", tags.len());
                    text.push_str(&key);
                    tags.push((key, code.into(), name.into(), marker == badge));
                    rest = tail;
                    continue;
                }
            }
        }
        text.push(marker);
    }
    text.push_str(rest);
    trace!("result=<private>");
    Ok((text, tags))
}

/// Replace non-overlapping foreground spans with placeholders.
/// Parameters: line - encoded row; colors - active marker mapping; starts - recognized opening characters.
/// Returns: body and ordered placeholder, text and color records.
#[pyfunction]
fn split_fg_segments(line: &str, colors: &Obj, starts: &str) -> PyResult<(String, Vec<Segment>)> {
    trace!("line=<private> colors=<display> starts={starts}");
    let mut text = String::new();
    let mut segments = Vec::new();
    let mut offset = 0;
    for (i, ch) in line.char_indices() {
        if i < offset || !starts.contains(ch) {
            continue;
        }
        let (end, color) = colors.get_item(ch)?.extract::<(char, String)>()?;
        let body = &line[i + ch.len_utf8()..];
        if let Some((value, tail)) = body.split_once(end) {
            let key = format!("\0FG{}\0", segments.len());
            text.push_str(&line[offset..i]);
            text.push_str(&key);
            segments.push((key, value.into(), color));
            offset = line.len() - tail.len();
        }
    }
    text.push_str(&line[offset..]);
    trace!("result=<private>");
    Ok((text, segments))
}

/// Extract an accepted deadline color at the start of a row.
/// Parameters: f - display facade; line - encoded row.
/// Returns: color and remainder, keeping invalid rows unchanged.
#[pyfunction]
fn split_deadline_bg_marker(f: &Obj, line: &str) -> PyResult<(String, String)> {
    trace!("f=<display> line=<private>");
    let mut result = ("", line);
    if let Some(body) = line.strip_prefix(f.getattr("DEADLINE_BG_ROW_MARKER")?.extract::<char>()?) {
        if let Some((code, rest)) = color_field(body, f.getattr("_DEADLINE_HEX_LEN")?.extract()?) {
            if valid_color(f, code)? {
                result = (code, rest);
            }
        }
    }
    trace!("result=<private>");
    Ok((result.0.into(), result.1.into()))
}

/// Strip a recognized leading row color marker.
/// Parameters: line - encoded row; colors - marker lookup.
/// Returns: recognized marker and remaining text.
#[pyfunction]
fn split_row_marker(line: &str, colors: &Obj) -> PyResult<(String, String)> {
    trace!("line=<private> colors=<display>");
    let mut chars = line.chars();
    let result = match chars.next() {
        Some(ch) if colors.contains(ch)? => (ch.to_string(), chars.as_str().into()),
        _ => (String::new(), line.into()),
    };
    trace!("result=<private>");
    Ok(result)
}

/// Clamp measured display dimensions to one or more pixels or cells.
/// Parameters: value - raw size.
/// Returns: converted positive integer.
#[pyfunction]
fn display_dimension<'py>(value: &Obj<'py>) -> PyResult<Obj<'py>> {
    trace!("value={value}");
    let int = value.py().get_type::<PyInt>();
    let n = int.call1((value,))?;
    let size = if n.lt(1)? { int.call1((1,))? } else { n };
    trace!("result={size}");
    Ok(size)
}

/// Keep the largest dimensions seen during this popup session.
/// Parameters: previous - held dimensions or None; natural - measured dimensions.
/// Returns: minimum width and height.
#[pyfunction]
fn sticky_popup_size<'py>(
    previous: &Obj<'py>,
    natural: &Obj<'py>,
) -> PyResult<(Obj<'py>, Obj<'py>)> {
    trace!("previous={previous} natural={natural}");
    let mut size = [
        display_dimension(&natural.get_item(0)?)?,
        display_dimension(&natural.get_item(1)?)?,
    ];
    if !previous.is_none() {
        for (i, held) in size.iter_mut().enumerate() {
            let old = display_dimension(&previous.get_item(i)?)?;
            if old.gt(&*held)? {
                *held = old;
            }
        }
    }
    let [w, h] = size;
    trace!("result=({w},{h})");
    Ok((w, h))
}

/// Determine whether horizontal scrolling hides the start of a row.
/// Parameters: offset - converted scroll position.
/// Returns: whether column zero is visible.
#[pyfunction]
fn selected_start_visible(offset: &Obj) -> PyResult<bool> {
    trace!("offset={offset}");
    let result = offset.le(0)?;
    trace!("result={result}");
    Ok(result)
}

/// Check both ends of a selected line using the current facade measurements.
/// Parameters: f - display facade; text - rendered label; pixels - character width; base - content cap; monitor - window cap; scroll - horizontal position.
/// Returns: true for no selection or a fully visible selection.
#[pyfunction]
fn selected_line_visible(
    f: &Obj,
    text: &Obj,
    pixels: &Obj,
    base: &Obj,
    monitor: &Obj,
    scroll: &Obj,
) -> PyResult<bool> {
    trace!(
        "f=<display> text=<private> pixels={pixels} base={base} monitor={monitor} scroll={scroll}"
    );
    let kw = [("pixels_per_char", pixels)].into_py_dict(f.py())?;
    let width = f.call_method("selected_line_width_px", (text,), Some(&kw))?;
    let mut visible = true;
    if !width.is_none() {
        let bounds = kw.copy()?;
        bounds.set_item("base_max_width_px", base)?;
        let content = f.call_method("required_content_width_px", (text,), Some(&bounds))?;
        let window = f.call_method(
            "notes_overlay_window_width_px",
            (text, content, monitor),
            Some(&kw),
        )?;
        let offset = f.py().get_type::<PyInt>().call1((scroll,))?;
        visible = selected_start_visible(&offset)? && offset.add(window)?.ge(width)?;
    }
    trace!("result={visible}");
    Ok(visible)
}

/// Expose Unicode marker and viewport operations.
/// Parameters: module - native review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    format::register(module)?;
    geometry::register(module)?;
    helper::register(module)?;
    overlay::register(module)?;
    placement::register(module)?;
    module.add_function(wrap_pyfunction!(split_age_pad, module)?)?;
    module.add_function(wrap_pyfunction!(split_display_suffix, module)?)?;
    module.add_function(wrap_pyfunction!(slot_display_number, module)?)?;
    module.add_function(wrap_pyfunction!(split_completion_footer_segments, module)?)?;
    module.add_function(wrap_pyfunction!(split_project_marker, module)?)?;
    module.add_function(wrap_pyfunction!(split_inline_project_segments, module)?)?;
    module.add_function(wrap_pyfunction!(split_tag_segments, module)?)?;
    module.add_function(wrap_pyfunction!(split_fg_segments, module)?)?;
    module.add_function(wrap_pyfunction!(split_deadline_bg_marker, module)?)?;
    module.add_function(wrap_pyfunction!(split_row_marker, module)?)?;
    module.add_function(wrap_pyfunction!(display_dimension, module)?)?;
    module.add_function(wrap_pyfunction!(sticky_popup_size, module)?)?;
    module.add_function(wrap_pyfunction!(selected_start_visible, module)?)?;
    module.add_function(wrap_pyfunction!(selected_line_visible, module)?)?;
    trace!("result=()");
    Ok(())
}
