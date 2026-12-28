//! Monitor limits and movement for GTK overlay presentations.
use super::{display_dimension, trace, Obj};
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict, PyInt},
};

/// Measure the window through the current GTK adapter.
/// Parameters: window - GTK adapter.
/// Returns: positive preferred dimensions.
fn preferred(window: &Obj) -> PyResult<(i64, i64)> {
    trace!("window=<gtk>");
    let result = (
        display_dimension(&window.call_method0("preferred_width")?)?.extract()?,
        display_dimension(&window.call_method0("preferred_height")?)?.extract()?,
    );
    trace!("result={result:?}");
    Ok(result)
}

/// Compute available corner space, retaining the configured minimum.
/// Parameters: widget - window class; monitor - monitor width; margin - horizontal inset.
/// Returns: minimum and maximum permitted width.
fn corner_limits(widget: &Obj, monitor: &Obj, margin: i64) -> PyResult<(i64, i64)> {
    trace!("widget=<class> monitor={monitor} margin={margin}");
    let minimum = widget.getattr("MIN_WRAP_WIDTH_PX")?.extract::<i64>()?;
    let width = display_dimension(monitor)?.extract::<i64>()?;
    let result = (minimum, width.saturating_sub(2 * margin).max(minimum));
    trace!("result={result:?}");
    Ok(result)
}

/// Clamp the wrap cap for a notification with horizontal margins.
/// Parameters: widget - overlay class; geometry - monitor rectangle; position - configured placement.
/// Returns: wrap width in pixels.
#[pyfunction]
fn overlay_wrap_width(widget: &Obj, geometry: &Obj, position: &str) -> PyResult<i64> {
    trace!("widget=<class> geometry={geometry} position={position}");
    let full = widget
        .call_method1("width_for_monitor_geometry", (geometry,))?
        .extract::<i64>()?;
    let result = if position == "center" {
        full
    } else {
        let margin = widget.getattr("MONITOR_EDGE_MARGIN_PX")?.extract()?;
        let (minimum, maximum) = corner_limits(widget, &geometry.get_item(2)?, margin)?;
        full.clamp(minimum, maximum)
    };
    trace!("result={result}");
    Ok(result)
}

/// Use mapped dimensions when a window provides them.
/// Parameters: window - GTK adapter; method - width or height callback name.
/// Returns: mapped measurement or zero for an absent callback.
fn mapped(window: &Obj, method: &str) -> PyResult<i64> {
    trace!("window=<gtk> method={method}");
    let result = if window.hasattr(method)? {
        window
            .py()
            .get_type::<PyInt>()
            .call1((window.call_method0(method)?,))?
            .extract()?
    } else {
        0
    };
    trace!("result={result}");
    Ok(result)
}

/// Place a notification using both realized and preferred measurements.
/// Parameters: h - helper; f - injected module; bounds - monitor rectangle.
/// Returns: None.
fn corner(h: &Obj, f: &Obj, bounds: &Obj) -> PyResult<()> {
    trace!("h=<helper> f=<module> bounds={bounds}");
    let window = h.getattr("_window")?;
    let widget = f.getattr("SequenceOverlayWindow")?;
    let margin = widget.getattr("MONITOR_EDGE_MARGIN_PX")?.extract()?;
    let (_, maximum) = corner_limits(&widget, &bounds.get_item(2)?, margin)?;
    let actual_width = mapped(&window, "actual_width")?;
    let actual_height = mapped(&window, "actual_height")?;
    let (width, height) = preferred(&window)?;
    let kw = PyDict::new(h.py());
    kw.set_item("position", h.getattr("_position")?)?;
    kw.set_item("window_width", width.max(actual_width).min(maximum))?;
    kw.set_item("window_height", height.max(actual_height))?;
    kw.set_item("bounds", bounds)?;
    kw.set_item("margin", margin)?;
    let target = f.call_method("corner_top_left", (), Some(&kw))?;
    window.call_method1("move_to", (target.get_item(0)?, target.get_item(1)?))?;
    trace!("result=()");
    Ok(())
}

/// Route a move to the active monitor anchor or configured corner.
/// Parameters: h - helper; f - injected module; bounds - monitor rectangle or None; center - optional fresh anchor.
/// Returns: None.
#[pyfunction]
fn overlay_place(h: &Obj, f: &Obj, bounds: &Obj, center: &Obj) -> PyResult<()> {
    trace!("h=<helper> f=<module> bounds={bounds} center={center}");
    if h.getattr("_position")?.eq("center")? || bounds.is_none() {
        let mut anchor = center.clone().unbind();
        if !center.is_truthy()? {
            anchor = h.getattr("_center_anchor")?.unbind();
            if !anchor.bind(h.py()).is_truthy()? {
                anchor = h
                    .getattr("_locator")?
                    .call_method0("locate_overlay_monitor_center")?
                    .unbind();
            }
        }
        if !center.is_none() {
            h.setattr("_center_anchor", center)?;
        }
        let kw = [("bounds", bounds)].into_py_dict(h.py())?;
        h.call_method("_move_to_position", (anchor,), Some(&kw))?;
    } else {
        corner(h, f, bounds)?;
    }
    trace!("result=()");
    Ok(())
}

/// Recenter after each resize until GTK settles or three moves have been made.
/// Parameters: h - helper; f - injected module; position - target anchor or None; bounds - usable monitor rectangle or None.
/// Returns: None.
#[pyfunction]
fn overlay_recenter(h: &Obj, f: &Obj, position: &Obj, bounds: &Obj) -> PyResult<()> {
    trace!("h=<helper> f=<module> position={position} bounds={bounds}");
    if !position.is_none() {
        h.call_method0("_drain_gtk_events")?;
        for _ in 0..3 {
            let window = h.getattr("_window")?;
            let (width, height) = preferred(&window)?;
            let kw = PyDict::new(h.py());
            kw.set_item("center_x", position.getattr("x")?)?;
            kw.set_item("center_y", position.getattr("y")?)?;
            kw.set_item("window_width", width)?;
            kw.set_item("window_height", height)?;
            kw.set_item("bounds", bounds)?;
            let target = f.call_method("centered_top_left", (), Some(&kw))?;
            let mut y = target.get_item(1)?;
            if h.getattr("_above_taskbar")?.is_truthy()? && !bounds.is_none() {
                let top = bounds.get_item(1)?.extract::<i64>()?;
                let available = bounds.get_item(3)?.extract::<i64>()?;
                let margin = f
                    .getattr("SequenceOverlayWindow")?
                    .getattr("MONITOR_EDGE_MARGIN_PX")?
                    .extract::<i64>()?;
                let lowest = top
                    .saturating_add(available)
                    .saturating_sub(margin)
                    .saturating_sub(height);
                y = top.max(lowest).into_pyobject(h.py())?.into_any();
            }
            window.call_method1("move_to", (target.get_item(0)?, y))?;
            if window.hasattr("ensure_selected_note_visible")? {
                window.call_method0("ensure_selected_note_visible")?;
            }
            h.call_method0("_drain_gtk_events")?;
            if preferred(&window)? == (width, height) {
                break;
            }
        }
    }
    trace!("result=()");
    Ok(())
}

/// Register placement functions.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(overlay_wrap_width, module)?)?;
    module.add_function(wrap_pyfunction!(overlay_place, module)?)?;
    module.add_function(wrap_pyfunction!(overlay_recenter, module)?)?;
    trace!("result=()");
    Ok(())
}
