//! Overlay pipe commands and presentation state. GTK remains on its owning thread.
use super::{trace, Obj};
use pyo3::{
    exceptions::PyValueError,
    prelude::*,
    types::{IntoPyDict, PyInt, PyTuple},
};

enum Command<'a> {
    Show(bool),
    Update(&'a str),
    Hide,
    Color(&'a str),
    Position(String),
    Center(Obj<'a>, bool),
    Hover(bool),
    InvalidHover(String),
    Quit,
    Ignore,
}

/// Split only the first space, preserving significant whitespace in updates.
/// Parameters: line - decoded protocol line.
/// Returns: normalized selector and untouched payload.
fn split_command(line: &str) -> (String, &str) {
    trace!("line=<private>");
    let (name, payload) = line.split_once(' ').unwrap_or((line, ""));
    let result = (name.trim().to_uppercase(), payload);
    trace!("result=<private>");
    result
}

/// Collapse consecutive repaints while preserving command boundaries.
/// Parameters: lines - complete decoded pipe lines.
/// Returns: ordered commands retaining only the latest adjacent update.
#[pyfunction]
fn coalesce_updates(lines: Vec<String>) -> Vec<String> {
    trace!("lines=<private>");
    let mut result = Vec::new();
    let mut previous_update = false;
    for line in lines {
        let update = split_command(&line).0 == "UPDATE";
        if update && previous_update {
            result.pop();
        }
        result.push(line);
        previous_update = update;
    }
    trace!("result=<private>");
    result
}

/// Check the optional fixed viewport dimensions.
/// Parameters: values - converted anchor coordinates with optional dimensions.
/// Returns: whether both viewport dimensions are positive when present.
fn valid_viewport(values: &[Obj]) -> PyResult<bool> {
    trace!("values={values:?}");
    let result = values.len() == 2 || (values[2].gt(0)? && values[3].gt(0)?);
    trace!("result={result}");
    Ok(result)
}

/// Convert center coordinates using Python's integer grammar, retaining arbitrary precision.
/// Parameters: py - interpreter; argument - center command operands.
/// Returns: accepted anchor tuple or None for a malformed request.
#[pyfunction]
fn center_request<'py>(py: Python<'py>, argument: &str) -> PyResult<Option<Obj<'py>>> {
    trace!("py=<interpreter> argument=<private>");
    let parts: Vec<_> = argument.split_whitespace().collect();
    let mut result = None;
    if matches!(parts.len(), 2 | 4) {
        let int = py.get_type::<PyInt>();
        let values = parts
            .into_iter()
            .map(|part| int.call1((part,)))
            .collect::<PyResult<Vec<_>>>();
        match values {
            Ok(values) if valid_viewport(&values)? => {
                result = Some(PyTuple::new(py, values)?.into_any())
            }
            Err(e) if !e.is_instance_of::<PyValueError>(py) => return Err(e),
            _ => {}
        }
    }
    trace!("result={result:?}");
    Ok(result)
}

/// Normalize the active command, delegating anchor conversion to the injected parser.
/// Parameters: f - helper module; line - pipe command.
/// Returns: typed command with ignored malformed anchors and unknown selectors.
fn parse<'a>(f: &Obj<'a>, line: &'a str) -> PyResult<Command<'a>> {
    trace!("f=<module> line=<private>");
    let (name, argument) = split_command(line);
    let result = match name.as_str() {
        "SHOW" => Command::Show(argument.trim().to_uppercase() == "CENTER"),
        "UPDATE" => Command::Update(argument),
        "HIDE" => Command::Hide,
        "COLOR" => Command::Color(argument.trim()),
        "POSITION" => Command::Position(argument.trim().to_lowercase()),
        "CENTER_AT" | "ABOVE_TASKBAR_AT" => {
            let request = f.call_method1("_parse_center_request", (argument,))?;
            if request.is_none() {
                Command::Ignore
            } else {
                Command::Center(request, name == "ABOVE_TASKBAR_AT")
            }
        }
        "HOVER" => match argument.trim().to_lowercase().as_str() {
            "on" => Command::Hover(true),
            "off" => Command::Hover(false),
            value => Command::InvalidHover(value.into()),
        },
        "QUIT" => Command::Quit,
        _ => Command::Ignore,
    };
    trace!("result=<private command>");
    Ok(result)
}

/// Apply a frame and correct corner placement after the first real measurement.
/// Parameters: h - helper; f - injected module; payload - escaped frame.
/// Returns: None.
fn update(h: &Obj, f: &Obj, payload: &str) -> PyResult<()> {
    trace!("h=<helper> f=<module> payload=<private>");
    let window = h.getattr("_window")?;
    let center = if h.getattr("_center_anchor_absolute")?.is_truthy()? {
        Some(h.getattr("_center_anchor")?)
    } else {
        None
    };
    let kw = [("center", center)].into_py_dict(h.py())?;
    let bounds = h.call_method("_overlay_monitor_bounds", (), Some(&kw))?;
    window.call_method1(
        "set_text",
        (f.call_method1("unescape_overlay_text", (payload,))?,),
    )?;
    let visible = window.call_method0("is_visible")?.is_truthy()?;
    h.call_method1("_move_to_selected_position", (&bounds,))?;
    if !visible && !h.getattr("_hidden_by_command")?.is_truthy()? {
        window.call_method0("show")?;
        h.call_method1("_move_to_selected_position", (&bounds,))?;
    }
    if window.call_method0("is_visible")?.is_truthy()?
        && h.getattr("_hover_enabled")?.is_truthy()?
    {
        h.call_method0("_start_hover_poll")?;
    }
    f.call_method1(
        "_debug",
        (format!("UPDATE chars={}", payload.chars().count()),),
    )?;
    trace!("result=()");
    Ok(())
}

/// Resolve a placement and discard focused anchors for edge notifications.
/// Parameters: h - helper; f - injected module; value - normalized placement.
/// Returns: None.
fn position(h: &Obj, f: &Obj, value: &str) -> PyResult<()> {
    trace!("h=<helper> f=<module> value=<private>");
    let chosen = match value {
        "top-left" | "top-center" | "top-right" | "bottom-left" | "bottom-center"
        | "bottom-right" | "right" | "left" => value,
        _ => "center",
    };
    h.setattr("_position", chosen)?;
    if chosen != "center" {
        h.call_method0("_clear_absolute_center_anchor")?;
    }
    f.call_method1("_debug", (format!("POSITION '{chosen}'"),))?;
    trace!("result=()");
    Ok(())
}

/// Toggle hover polling only while the requested window is visible.
/// Parameters: h - helper; f - injected module; enabled - hover preference.
/// Returns: None.
fn hover(h: &Obj, f: &Obj, enabled: bool) -> PyResult<()> {
    trace!("h=<helper> f=<module> enabled={enabled}");
    h.setattr("_hover_enabled", enabled)?;
    if !enabled {
        h.call_method0("_stop_hover_poll")?;
    } else if h
        .getattr("_window")?
        .call_method0("is_visible")?
        .is_truthy()?
    {
        h.call_method0("_start_hover_poll")?;
    }
    f.call_method1(
        "_debug",
        (if enabled {
            "HOVER enabled=True"
        } else {
            "HOVER enabled=False"
        },),
    )?;
    trace!("result=()");
    Ok(())
}

/// Dispatch a decoded frame to the helper's current callbacks.
/// Parameters: h - helper; f - injected module; line - complete pipe command.
/// Returns: false for shutdown and true otherwise.
#[pyfunction]
fn overlay_command(h: &Obj, f: &Obj, line: &str) -> PyResult<bool> {
    trace!("h=<helper> f=<module> line=<private>");
    let mut running = true;
    match parse(f, line)? {
        Command::Show(centered) => {
            let kw = [("centered", centered)].into_py_dict(h.py())?;
            h.call_method("_show", (), Some(&kw))?;
        }
        Command::Update(payload) => update(h, f, payload)?,
        Command::Hide => {
            h.setattr("_hidden_by_command", true)?;
            h.call_method0("_clear_absolute_center_anchor")?;
            h.call_method0("_stop_hover_poll")?;
            let window = h.getattr("_window")?;
            window.call_method0("hide")?;
            f.call_method1(
                "_debug",
                (format!(
                    "HIDE -> visible={}",
                    window.call_method0("is_visible")?
                ),),
            )?;
        }
        Command::Color(value) => {
            h.setattr(
                "_review",
                f.getattr("CODE_REVIEW_OVERLAY_COLOR")?.eq(value)?,
            )?;
            let color = (!matches!(value, "" | "default")).then_some(value);
            h.getattr("_window")?.call_method1("set_color", (color,))?;
            f.call_method1("_debug", (format!("COLOR {:?}", value),))?;
        }
        Command::Position(value) => position(h, f, &value)?,
        Command::Center(request, above) => {
            h.call_method1("_arm_center_request", (request,))?;
            h.setattr("_above_taskbar", above)?;
        }
        Command::Hover(enabled) => hover(h, f, enabled)?,
        Command::InvalidHover(value) => {
            f.call_method1(
                "_debug",
                (format!("HOVER ignored invalid value={value:?}"),),
            )?;
        }
        Command::Quit => {
            h.call_method0("_stop_hover_poll")?;
            running = false;
        }
        Command::Ignore => {}
    }
    trace!("result={running}");
    Ok(running)
}

/// Consume an absolute anchor once, otherwise fall back to the locator.
/// Parameters: h - helper; f - injected module; centered - force centered placement.
/// Returns: None.
#[pyfunction]
fn overlay_show(h: &Obj, f: &Obj, centered: bool) -> PyResult<()> {
    trace!("h=<helper> f=<module> centered={centered}");
    let window = h.getattr("_window")?;
    h.setattr("_hidden_by_command", false)?;
    if centered {
        h.setattr("_position", "center")?;
    }
    window.call_method1("set_text", ("",))?;
    let at_center = h.getattr("_position")?.eq("center")?;
    let absolute = at_center
        && h.getattr("_center_anchor_absolute")?.is_truthy()?
        && h.getattr("_center_at_pending")?.is_truthy()?
        && !h.getattr("_center_anchor")?.is_none();
    let center = if absolute {
        let anchor = h.getattr("_center_anchor")?;
        h.setattr("_center_at_pending", false)?;
        f.call_method1(
            "_debug",
            (format!(
                "SHOW using CENTER_AT x={} y={}",
                anchor.getattr("x")?,
                anchor.getattr("y")?
            ),),
        )?;
        anchor
    } else {
        if at_center {
            h.call_method0("_clear_absolute_center_anchor")?;
        }
        let anchor = h
            .getattr("_locator")?
            .call_method0("locate_overlay_monitor_center")?;
        if at_center {
            h.setattr("_center_anchor", &anchor)?;
            h.setattr("_center_anchor_absolute", false)?;
        }
        anchor
    };
    let kw = [("center", absolute.then_some(&center))].into_py_dict(h.py())?;
    let bounds = h.call_method("_overlay_monitor_bounds", (), Some(&kw))?;
    let kw = [("center", &center)].into_py_dict(h.py())?;
    h.call_method("_move_to_selected_position", (&bounds,), Some(&kw))?;
    window.call_method0("show")?;
    h.call_method0("_start_hover_poll")?;
    h.call_method1("_move_to_selected_position", (&bounds,))?;
    f.call_method1(
        "_debug",
        (format!(
            "SHOW -> position={center} absolute={} bounds={bounds} hover={}",
            h.getattr("_center_anchor_absolute")?,
            h.getattr("_hover_enabled")?
        ),),
    )?;
    trace!("result=()");
    Ok(())
}

/// Register pipe and presentation operations.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(coalesce_updates, module)?)?;
    module.add_function(wrap_pyfunction!(center_request, module)?)?;
    module.add_function(wrap_pyfunction!(overlay_command, module)?)?;
    module.add_function(wrap_pyfunction!(overlay_show, module)?)?;
    trace!("result=()");
    Ok(())
}
