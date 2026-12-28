//! Window sizing policy. GTK objects and their lifetimes remain with the caller.
use super::{display_dimension, trace, Obj};
use pyo3::{
    exceptions::{PyException, PyTypeError, PyValueError},
    prelude::*,
    types::{IntoPyDict, PyInt},
};

/// Normalize either viewport or line wrapping caps.
/// Parameters: width - optional requested pixel count.
/// Returns: a positive cap or None for absent, false or invalid values.
#[pyfunction]
fn window_cap<'py>(width: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("width={width}");
    let py = width.py();
    let result = match width
        .is_truthy()
        .and_then(|enabled| enabled.then(|| display_dimension(width)).transpose())
    {
        Ok(cap) => cap,
        Err(err)
            if err.is_instance_of::<PyTypeError>(py) || err.is_instance_of::<PyValueError>(py) =>
        {
            None
        }
        Err(err) => return Err(err),
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Compute glyph spacing from the two GTK probes.
/// Parameters: wide - width of the longer label; base - single-glyph width; extra - additional glyph count.
/// Returns: average pixel advance or the fallback for an unmeasurable font.
#[pyfunction]
fn glyph_advance(wide: i64, base: i64, extra: usize) -> f64 {
    trace!("wide={wide} base={base} extra={extra}");
    let result = if wide <= base || extra == 0 {
        8.0
    } else {
        (wide as f64 - base as f64) / extra as f64
    };
    trace!("result={result}");
    result
}

/// Choose a wrapping width from the monitor bounds.
/// Parameters: monitor - screen width; margin - horizontal margin on each side; minimum - configured lower limit.
/// Returns: usable width.
#[pyfunction]
fn monitor_wrap_width(monitor: &Obj, margin: i64, minimum: i64) -> PyResult<i64> {
    trace!("monitor={monitor} margin={margin} minimum={minimum}");
    let width = monitor
        .py()
        .get_type::<PyInt>()
        .call1((monitor,))?
        .extract::<i64>()?;
    let result = width
        .saturating_sub(margin.saturating_mul(2))
        .max(1)
        .max(minimum);
    trace!("result={result}");
    Ok(result)
}

/// Select the primary monitor, supporting index and object APIs.
/// Parameters: display - current GDK display or None; fallback - width when no monitor is available; measure - monitor rectangle callback.
/// Returns: default wrapping width.
#[pyfunction]
fn primary_wrap_width(display: &Obj, fallback: &Obj, measure: &Obj) -> PyResult<Py<PyAny>> {
    trace!("display=<gdk> fallback={fallback} measure=<callback>");
    let py = display.py();
    let mut result = fallback.clone().unbind();
    if !display.is_none() {
        let n = display.call_method0("get_n_monitors")?.extract::<usize>()?;
        if n > 0 {
            let primary = display.call_method0("get_primary_monitor")?;
            let monitor = if primary.is_none() {
                display.call_method1("get_monitor", (0,))?
            } else if primary.is_instance_of::<PyInt>() {
                let i = if primary.lt(0)? {
                    0
                } else if primary.ge(n)? {
                    n - 1
                } else {
                    primary.extract()?
                };
                display.call_method1("get_monitor", (i,))?
            } else {
                primary
            };
            let bounds = monitor.call_method0("get_geometry")?;
            if !bounds.is_none() {
                let int = py.get_type::<PyInt>();
                let rect = (
                    int.call1((bounds.getattr("x")?,))?,
                    int.call1((bounds.getattr("y")?,))?,
                    display_dimension(&bounds.getattr("width")?)?,
                    display_dimension(&bounds.getattr("height")?)?,
                );
                result = measure.call1((rect,))?.unbind();
            }
        }
    }
    trace!("result={}", result.bind(py));
    Ok(result)
}

/// Read one dimension of a visible popup, tolerating unmapped GTK windows.
/// Parameters: getter - optional window size callback; visible - mapped state callback; axis - width or height index.
/// Returns: measured dimension or zero.
#[pyfunction]
fn actual_dimension(getter: &Obj, visible: &Obj, axis: usize) -> PyResult<i64> {
    trace!("getter=<callback> visible=<callback> axis={axis}");
    let py = getter.py();
    let mut result = 0;
    if !getter.is_none() && visible.call0()?.is_truthy()? {
        let measured = getter
            .call0()
            .and_then(|size| size.get_item(axis))
            .and_then(|value| py.get_type::<PyInt>().call1((value,)))
            .and_then(|value| value.extract());
        result = match measured {
            Ok(n) => n,
            Err(e) if e.is_instance_of::<PyException>(py) => 0,
            Err(e) => return Err(e),
        };
    }
    trace!("result={result}");
    Ok(result)
}

/// Check whether GTK supplied an area that can receive hover events.
/// Parameters: width - mapped width; height - mapped height.
/// Returns: true for a positive area.
fn has_area(width: i64, height: i64) -> bool {
    trace!("width={width} height={height}");
    let result = width > 0 && height > 0;
    trace!("result={result}");
    result
}

/// Combine a window origin with its measured dimensions.
/// Parameters: x - left edge; y - top edge; width - actual width; height - actual height.
/// Returns: screen rectangle or no hover target.
#[pyfunction]
fn window_bounds(
    x: &Obj,
    y: &Obj,
    width: i64,
    height: i64,
) -> PyResult<Option<(i64, i64, i64, i64)>> {
    trace!("x={x} y={y} width={width} height={height}");
    let result = if has_area(width, height) {
        let int = x.py().get_type::<PyInt>();
        Some((
            int.call1((x,))?.extract()?,
            int.call1((y,))?.extract()?,
            width,
            height,
        ))
    } else {
        None
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Choose a fixed, natural or measured popup dimension.
/// Parameters: fixed - fixed viewport or None; getter - preferred size callback; axis - horizontal or vertical axis; fallback - content measurement callback for missing natural width.
/// Returns: preferred pixel count.
#[pyfunction]
fn preferred_dimension(
    fixed: &Obj,
    getter: &Obj,
    axis: usize,
    fallback: &Obj,
) -> PyResult<Py<PyAny>> {
    trace!("fixed={fixed} getter=<callback> axis={axis} fallback=<callback>");
    let py = fixed.py();
    let result = if !fixed.is_none() {
        fixed.get_item(axis)?
    } else if axis == 1 {
        getter.call0()?.get_item(1)?.getattr("height")?
    } else {
        let int = py.get_type::<PyInt>();
        let natural = if getter.is_none() {
            int.call0()?
        } else {
            int.call1((getter.call0()?.get_item(1)?.getattr("width")?,))?
        };
        if natural.gt(0)? {
            natural
        } else {
            fallback.call0()?
        }
    };
    trace!("result={result}");
    Ok(result.unbind())
}

/// Fit measured text to the monitor if horizontal scrolling is enabled.
/// Parameters: f - display facade; text - rendered label; content - text width; viewport - monitor cap; pixels - glyph advance.
/// Returns: constrained popup width.
#[pyfunction]
fn fit_content_width(
    f: &Obj,
    text: &Obj,
    content: &Obj,
    viewport: &Obj,
    pixels: &Obj,
) -> PyResult<Py<PyAny>> {
    trace!("f=<display> text=<private> content={content} viewport={viewport} pixels={pixels}");
    let result = if viewport.is_none() {
        display_dimension(content)?
    } else {
        let kw = [("pixels_per_char", pixels)].into_py_dict(f.py())?;
        f.call_method(
            "notes_overlay_window_width_px",
            (text, content, viewport),
            Some(&kw),
        )?
    };
    trace!("result={result}");
    Ok(result.unbind())
}

/// Decide whether review styling and the current viewport need changes.
/// Parameters: limits - requested review size; previous - prior review limits; fixed - active viewport.
/// Returns: restyle and resize flags, preserving later history overrides.
#[pyfunction]
fn review_transition(limits: &Obj, previous: &Obj, fixed: &Obj) -> PyResult<(bool, bool)> {
    trace!("limits={limits} previous={previous} fixed={fixed}");
    let result = (
        limits.ne(previous)?,
        limits.ne(fixed)? && (limits.is_truthy()? || fixed.eq(previous)?),
    );
    trace!("result={result:?}");
    Ok(result)
}

/// Choose natural sizing, vertical scrolling and background styling.
/// Parameters: size - requested viewport; review - active review limits.
/// Returns: propagate natural size, allow scrolling and paint overlay background.
#[pyfunction]
fn viewport_policy(size: &Obj, review: &Obj) -> PyResult<(bool, bool, bool)> {
    trace!("size={size} review={review}");
    let result = (
        size.is_none(),
        size.is_truthy()?,
        !size.is_none() && !review.is_truthy()?,
    );
    trace!("result={result:?}");
    Ok(result)
}

/// Wrap prose in contiguous runs while keeping framed code rows intact.
/// Parameters: f - display facade; text - original overlay; maximum - width cap; budget - characters per row; measure - Pango callback.
/// Returns: formatted text with verbatim code rows.
#[pyfunction]
fn wrap_window_text(
    f: &Obj,
    text: &str,
    maximum: &Obj,
    budget: &Obj,
    measure: &Obj,
) -> PyResult<String> {
    trace!("f=<display> text=<private> maximum={maximum} budget={budget} measure=<callback>");
    let result = if text.is_empty() || maximum.is_none() || budget.is_none() {
        text.to_owned()
    } else {
        let marker = f.getattr("CODE_ROW_START")?.extract::<String>()?;
        let kw = [("measure", measure)].into_py_dict(f.py())?;
        let mut chunks = Vec::<String>::new();
        let mut prose = Vec::new();
        for row in text.split('\n').map(Some).chain(std::iter::once(None)) {
            match row {
                Some(line) if !line.starts_with(&marker) => prose.push(line),
                other => {
                    if !prose.is_empty() {
                        chunks.push(
                            f.call_method(
                                "format_notes_overlay_text",
                                (prose.join("\n"), budget),
                                Some(&kw),
                            )?
                            .extract()?,
                        );
                        prose.clear();
                    }
                    if let Some(line) = other {
                        chunks.push(line.to_owned());
                    }
                }
            }
        }
        chunks.join("\n")
    };
    trace!("result=<private>");
    Ok(result)
}

/// Export overlay geometry operations.
/// Parameters: module - Python review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(window_cap, module)?)?;
    module.add_function(wrap_pyfunction!(glyph_advance, module)?)?;
    module.add_function(wrap_pyfunction!(monitor_wrap_width, module)?)?;
    module.add_function(wrap_pyfunction!(primary_wrap_width, module)?)?;
    module.add_function(wrap_pyfunction!(actual_dimension, module)?)?;
    module.add_function(wrap_pyfunction!(window_bounds, module)?)?;
    module.add_function(wrap_pyfunction!(preferred_dimension, module)?)?;
    module.add_function(wrap_pyfunction!(fit_content_width, module)?)?;
    module.add_function(wrap_pyfunction!(review_transition, module)?)?;
    module.add_function(wrap_pyfunction!(viewport_policy, module)?)?;
    module.add_function(wrap_pyfunction!(wrap_window_text, module)?)?;
    trace!("result=()");
    Ok(())
}
