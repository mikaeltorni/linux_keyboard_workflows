//! Assemble project counters, completion bars and calendar frames.
use super::{trace, Obj};
use pyo3::{
    exceptions::{PyTypeError, PyValueError},
    prelude::*,
    types::{IntoPyDict, PyInt},
};

/// Read a count using the same integer grammar as the overlay.
/// Parameters: value - optional count.
/// Returns: normalized integer or no usable count.
fn count<'py>(value: &Obj<'py>) -> PyResult<Option<Obj<'py>>> {
    trace!("value={value}");
    let py = value.py();
    let result = match py.get_type::<PyInt>().call1((value,)) {
        Ok(n) => Some(n),
        Err(e) if e.is_instance_of::<PyTypeError>(py) || e.is_instance_of::<PyValueError>(py) => {
            None
        }
        Err(e) => return Err(e),
    };
    trace!("result={result:?}");
    Ok(result)
}

/// Check whether a diff is meaningful.
/// Parameters: a - added lines; d - removed lines.
/// Returns: true for nonnegative counts with at least one change.
fn changed(a: &Obj, d: &Obj) -> PyResult<bool> {
    trace!("a={a} d={d}");
    let result = a.ge(0)? && d.ge(0)? && (a.gt(0)? || d.gt(0)?);
    trace!("result={result}");
    Ok(result)
}

/// Place a value inside a pair of display markers.
/// Parameters: f - display facade; name - marker stem; text - content.
/// Returns: decorated run.
fn run(f: &Obj, name: &str, text: &str) -> PyResult<String> {
    trace!("f=<display> name={name} text={text}");
    let result = format!(
        "{}{}{}",
        f.getattr(format!("{name}_FG_MARKER").as_str())?,
        text,
        f.getattr(format!("{name}_FG_END").as_str())?
    );
    trace!("result={result}");
    Ok(result)
}

/// Format changed line counts.
/// Parameters: f - display facade; added - added lines; removed - deleted lines.
/// Returns: colored suffix.
#[pyfunction]
fn format_diff_stat_suffix(f: &Obj, added: &Obj, removed: &Obj) -> PyResult<String> {
    trace!("f=<display> added={added} removed={removed}");
    let mut result = String::new();
    if !added.is_none() && !removed.is_none() {
        if let Some(a) = count(added)? {
            if let Some(d) = count(removed)? {
                if changed(&a, &d)? {
                    result = format!(
                        " {}/{}",
                        run(f, "DIFF_ADD", &format!("+{a}"))?,
                        run(f, "DIFF_DEL", &format!("-{d}"))?
                    );
                }
            }
        }
    }
    trace!("result={result}");
    Ok(result)
}

/// Format a multi-checkout badge.
/// Parameters: f - display facade; value - dirty checkout count.
/// Returns: badge or empty text.
#[pyfunction]
fn format_dirty_worktree_tag(f: &Obj, value: &Obj) -> PyResult<String> {
    trace!("f=<display> value={value}");
    let mut result = String::new();
    if let Some(n) = count(value)? {
        if n.ge(2)? {
            result = format!(" {}", run(f, "DIFF_ADD", &format!("[{n}]"))?);
        }
    }
    trace!("result={result}");
    Ok(result)
}

/// Decorate an automatic monitor assignment.
/// Parameters: f - display facade; monitor - default monitor number.
/// Returns: monitor label or empty text.
#[pyfunction]
fn format_default_monitor_label(f: &Obj, monitor: &Obj) -> PyResult<String> {
    trace!("f=<display> monitor={monitor}");
    let result = if monitor.is_none() {
        String::new()
    } else {
        run(f, "RED", &format!("M{monitor}"))?
    };
    trace!("result={result}");
    Ok(result)
}

/// Select a repository visibility color.
/// Parameters: f - display facade; visibility - repository classification.
/// Returns: marker run or empty text.
#[pyfunction]
fn format_visibility_indicator(f: &Obj, visibility: &Obj) -> PyResult<String> {
    trace!("f=<display> visibility={visibility}");
    let result = match visibility.extract::<String>().as_deref() {
        Ok(v @ ("public" | "private" | "unknown")) => format!(
            " {}",
            run(f, &format!("{}_VIS", v.to_uppercase()), &format!("[{v}]"))?
        ),
        _ => String::new(),
    };
    trace!("result={result}");
    Ok(result)
}

/// Assemble a progress gauge with the configured cell width.
/// Parameters: f - display facade; percent - progress; done - completed; total - tasks; width - gauge cells.
/// Returns: formatted completion text.
fn gauge(f: &Obj, percent: &Obj, done: &Obj, total: &Obj, width: &Obj) -> PyResult<String> {
    trace!("f=<display> percent={percent} done={done} total={total} width={width}");
    let kw = [("width", width)].into_py_dict(f.py())?;
    let result = f
        .call_method("format_completion_text", (percent, done, total), Some(&kw))?
        .extract()?;
    trace!("result={result}");
    Ok(result)
}

/// Normalize optional project fields, ignoring incomplete diff pairs.
/// Parameters: row - project tuple.
/// Returns: twelve fields in wire order.
fn project_fields<'py>(row: &Obj<'py>) -> PyResult<Vec<Obj<'py>>> {
    trace!("row=<private>");
    let py = row.py();
    let mut fields = row.extract::<Vec<Obj>>()?;
    if fields.len() < 6 {
        return Err(PyValueError::new_err("expected six project fields"));
    }
    if fields.len() == 10 {
        fields.pop();
    }
    if fields.len() == 7 || fields.len() == 6 {
        fields.resize_with(7, || py.None().into_bound(py));
        fields.push(pyo3::types::PyString::new(py, "").into_any());
    }
    fields.resize_with(12, || py.None().into_bound(py));
    trace!("result=<private>");
    Ok(fields)
}

/// Expand a project record into a single footer segment.
/// Parameters: f - display facade; row - project fields; width - gauge width.
/// Returns: decorated segment.
fn segment(f: &Obj, row: &Obj, width: &Obj) -> PyResult<String> {
    trace!("f=<display> row=<private> width={width}");
    let py = f.py();
    let fields = project_fields(row)?;
    let mut bar = String::new();
    if let Some(done) = count(&fields[4])? {
        if let Some(total) = count(&fields[5])? {
            if total.gt(0)? || done.gt(0)? {
                let progress = gauge(f, &fields[3], &done, &total, width)?;
                if !progress.is_empty() {
                    bar = format!("  {progress}");
                }
            }
        }
    }
    let kw = [("banks", 2)].into_py_dict(py)?;
    let mut digit = f
        .call_method("slot_display_number", (fields[0].sub(1)?,), Some(&kw))?
        .to_string();
    if digit.is_empty() {
        digit = fields[0].to_string();
    }
    let ahead = f.call_method1("format_unpushed_suffix", (&fields[6],))?;
    let age = f.call_method1("format_commit_age_suffix", (&fields[8],))?;
    let diff = f.call_method1("format_diff_stat_suffix", (&fields[9], &fields[10]))?;
    let dirty = f.call_method1("format_dirty_worktree_tag", (&fields[11],))?;
    let prefix = f.call_method1("project_row_prefix", (&fields[2], &fields[7]))?;
    let result = format!(
        "{prefix}{digit} - {}{dirty}{diff}{bar}{ahead}{age}",
        fields[1]
    );
    trace!("result=<private>");
    Ok(result)
}

/// Pack project segments into rows.
/// Parameters: f - display facade; projects - ordered records; width - gauge cells; budget - row limit.
/// Returns: packed footer.
#[pyfunction]
fn format_completion_footer(
    f: &Obj,
    projects: &Obj,
    width: &Obj,
    budget: &Obj,
) -> PyResult<Vec<String>> {
    trace!("f=<display> projects=<private> width={width} budget={budget}");
    let mut rows = Vec::new();
    for row in projects.try_iter()? {
        rows.push(segment(f, &row?, width)?);
    }
    if !rows.is_empty() {
        rows = f
            .call_method1("_pack_completion_footer_segments", (rows, budget))?
            .extract()?;
    }
    trace!("result=<private>");
    Ok(rows)
}

/// Compose the centered footer status header.
/// Parameters: f - facade; ahead - nonpublic commits; done - completed; total - tasks; block - block width; public - public commits; off - off-main commits; width - gauge cells; disabled - auto-push state.
/// Returns: positioned header or no content.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
fn format_completion_footer_header(
    f: &Obj,
    ahead: &Obj,
    done: &Obj,
    total: &Obj,
    block: &Obj,
    public: &Obj,
    off: &Obj,
    width: &Obj,
    disabled: bool,
) -> PyResult<Option<String>> {
    trace!("f=<display> ahead={ahead} done={done} total={total} block={block} public={public} off={off} width={width} disabled={disabled}");
    let mut result = None;
    if block.ge(1)? {
        let mut clusters = Vec::new();
        let mut visible = 0;
        let mut counter = String::new();
        if ahead.gt(0)? || public.gt(0)? {
            counter = format!("unpushed {ahead} | {public}");
            if off.gt(0)? {
                counter.push_str(&format!(" off main: {off}"));
            }
        } else if off.gt(0)? {
            counter = format!("OFF MAIN/MASTER: {off}");
        }
        if !counter.is_empty() {
            visible += counter.chars().count();
            clusters.push(run(f, "RED", &counter)?);
        }
        if total.gt(0)? {
            let percent = done.mul(100)?.div(total)?.call_method0("__round__")?;
            let progress = format!("TOTAL {}", gauge(f, &percent, done, total, width)?);
            visible += progress.chars().count();
            clusters.push(progress);
        }
        if !clusters.is_empty() {
            let sep = f.getattr("_HEADER_CLUSTER_SEP")?.to_string();
            visible += sep.chars().count() * (clusters.len() - 1);
            result = f
                .call_method1(
                    "_position_completion_header",
                    (clusters.join(&sep), block, visible, disabled),
                )?
                .extract()?;
        }
    }
    trace!("result={result:?}");
    Ok(result)
}

/// Build the daily checklist.
/// Parameters: f - display facade; items - ordered tasks and completion flags.
/// Returns: multiline checklist.
#[pyfunction]
fn format_daily_box(f: &Obj, items: &Obj) -> PyResult<String> {
    trace!("f=<display> items=<private>");
    let mut lines = vec!["★ daily".to_owned()];
    for (i, item) in items
        .try_iter()?
        .take(f.getattr("MAX_DAILY_SLOTS")?.extract()?)
        .enumerate()
    {
        let (text, done) = item?.extract::<(Obj, Obj)>()?;
        let digit = f.getattr("DAILY_SLOT_DIGITS")?.get_item(i)?;
        let prefix = if done.is_truthy()? {
            f.getattr("DONE_ROW_MARKER")?.to_string()
        } else {
            String::new()
        };
        lines.push(format!("{prefix}{digit} {text}"));
    }
    let result = lines.join("\n");
    trace!("result=<private>");
    Ok(result)
}

/// Draw an overflow message in the remaining calendar lane.
/// Parameters: f - display facade; w - frame width; hidden - omitted items.
/// Returns: framed message.
fn overflow(f: &Obj, w: usize, hidden: usize) -> PyResult<String> {
    trace!("f=<display> w={w} hidden={hidden}");
    let py = f.py();
    let inner = pyo3::types::PyList::new(py, vec![" "; w - 2])?;
    f.call_method1(
        "_timeline_write",
        (&inner, format!(" … +{} more not shown ", hidden), 1),
    )?;
    let side = f.getattr("_BOX_V")?;
    let kw = [("left", &side), ("right", &side)].into_py_dict(py)?;
    let result = f
        .call_method(
            "_timeline_frame_row",
            (inner.extract::<Vec<String>>()?.concat(),),
            Some(&kw),
        )?
        .extract()?;
    trace!("result={result}");
    Ok(result)
}

/// Render the event calendar at the available width.
/// Parameters: f - facade; items - events and deadlines; width - optional row width; direction - time axis; hours - time range; empty - draw an empty frame.
/// Returns: multiline frame or empty text.
#[pyfunction]
fn format_event_timeline(
    f: &Obj,
    items: &Obj,
    width: &Obj,
    direction: &Obj,
    hours: &Obj,
    empty: bool,
) -> PyResult<String> {
    trace!("f=<display> items=<private> width={width} direction={direction} hours={hours} empty={empty}");
    let mut lines = Vec::<String>::new();
    if empty || items.is_truthy()? {
        let py = f.py();
        let w = if width.is_none() {
            f.getattr("TIMELINE_DEFAULT_WIDTH")?
        } else {
            py.get_type::<PyInt>().call1((width,))?
        };
        let w = w
            .extract::<isize>()?
            .max(f.getattr("TIMELINE_MIN_WIDTH")?.extract()?) as usize;
        let duration = super::display_dimension(hours)?;
        let mut events = 0;
        let all = items.extract::<Vec<Obj>>()?;
        for item in &all {
            if item.getattr("kind")?.eq("event")? {
                events += 1;
            }
        }
        let summary = f.call_method1("_timeline_summary", (events, all.len() - events))?;
        let kw = [("direction", direction), ("hours", &duration)].into_py_dict(py)?;
        lines.push(
            f.call_method("_timeline_top_border", (summary, w), Some(&kw))?
                .extract()?,
        );
        lines.push(
            f.call_method1("_timeline_hour_labels", (w, &duration))?
                .extract()?,
        );
        lines.push(
            f.call_method1("_timeline_ruler", (w, &duration))?
                .extract()?,
        );
        let shown = all.len().min(f.getattr("TIMELINE_MAX_LANES")?.extract()?);
        for item in &all[..shown] {
            let lane = f.call_method1("_build_event_box", (item, w, &duration))?;
            lines.extend(
                f.call_method1("_timeline_lane_rows", (vec![lane], w))?
                    .extract::<Vec<String>>()?,
            );
        }
        if shown < all.len() {
            lines.push(overflow(f, w, all.len() - shown)?);
        }
        lines.push(format!(
            "{}{}{}",
            f.getattr("_BOX_BL")?,
            f.getattr("_BOX_H")?.to_string().repeat(w - 2),
            f.getattr("_BOX_BR")?
        ));
    }
    let result = lines.join("\n");
    trace!("result=<private>");
    Ok(result)
}

/// Format the collapsed multiline hint.
/// Parameters: extra - hidden line count.
/// Returns: singular, plural or empty hint.
#[pyfunction]
fn format_extra_lines_hint(extra: &Obj) -> PyResult<String> {
    trace!("extra={extra}");
    let result = if extra.le(0)? {
        String::new()
    } else if extra.eq(1)? {
        format!("+{extra} line")
    } else {
        format!("+{extra} lines")
    };
    trace!("result={result}");
    Ok(result)
}

/// Expose display operations to the Python facade.
/// Parameters: module - review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(format_extra_lines_hint, module)?)?;
    module.add_function(wrap_pyfunction!(format_event_timeline, module)?)?;
    module.add_function(wrap_pyfunction!(format_daily_box, module)?)?;
    module.add_function(wrap_pyfunction!(format_completion_footer_header, module)?)?;
    module.add_function(wrap_pyfunction!(format_completion_footer, module)?)?;
    module.add_function(wrap_pyfunction!(format_visibility_indicator, module)?)?;
    module.add_function(wrap_pyfunction!(format_default_monitor_label, module)?)?;
    module.add_function(wrap_pyfunction!(format_dirty_worktree_tag, module)?)?;
    module.add_function(wrap_pyfunction!(format_diff_stat_suffix, module)?)?;
    trace!("result=()");
    Ok(())
}
