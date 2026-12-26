//! Lay out the visible diff beside its review map. Keep Git text in Python strings.
use super::{Lines, Object};
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PySet, PySlice, PyString, PyTuple};

/// Account for extra checkout header rows when reserving page space.
/// Parameters: c - review controller; facade - monitor sizing helpers.
/// Returns: available diff rows.
#[pyfunction]
pub fn visible_rows(c: &Object, facade: &Object) -> PyResult<usize> {
    trace!("c=<controller> facade=<module>");
    let mut rows: usize = facade
        .call_method1(
            "visible_diff_rows_for_height",
            (c.getattr("_screen_height_px")?,),
        )?
        .extract()?;
    if !c.getattr("workspace")?.is_none()
        && !c.getattr("_push_review")?.is_truthy()?
        && !c.call_method0("_multiple_cli_worktrees")?.is_truthy()?
    {
        let header = c.call_method0("_review_worktree_indicator")?.len()?;
        rows = rows.saturating_sub(header.saturating_sub(1)).max(1);
    }
    trace!("result={rows}");
    Ok(rows)
}

/// Mark the selected line on the first visible continuation row and pad the page.
/// Parameters: c - controller; facade - markers and binary search; file - selected file.
/// Returns: full-height list of wrapped rows.
#[pyfunction]
pub fn fixed_page<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    file: &Object<'py>,
) -> PyResult<Lines<'py>> {
    trace!("c=<controller> facade=<module> file=<private>");
    let py = c.py();
    let size: usize = c.call_method0("_visible_diff_rows")?.extract()?;
    let visual = c.call_method1("_visual_diff_rows", (file,))?;
    let rows = visual.get_item(0)?;
    let owners = visual.get_item(1)?;
    let (start, end, _, _): (usize, usize, usize, usize) =
        c.call_method1("_page_metrics", (file,))?.extract()?;
    let page = PyList::new(py, rows.downcast::<PyTuple>()?.get_slice(start, end).iter())?;
    let position: usize = facade
        .getattr("bisect")?
        .call_method1("bisect_left", (owners, c.getattr("line_index")?))?
        .extract()?;
    let index = position.saturating_sub(start);
    if index < page.len() {
        let row = page.get_item(index)?;
        let marker = row.get_item(PySlice::new(py, 0, 1, 1))?;
        if facade.getattr("REVIEW_ROW_MARKERS")?.contains(&marker)? {
            let tail = row.get_item(PySlice::new(py, 3, isize::MAX, 1))?;
            page.set_item(index, marker.add("▶ ")?.add(tail)?)?;
        }
    }
    for _ in page.len()..size {
        page.append("")?;
    }
    trace!("result=<{} private rows>", page.len());
    Ok(page)
}

/// Join the current diff and map without changing the last page height.
/// Parameters: c - active review controller.
/// Returns: header and visible two-column rows.
#[pyfunction]
pub fn mapped_page<'py>(c: &Object<'py>) -> PyResult<Lines<'py>> {
    trace!("c=<controller>");
    let file = c.call_method0("_file")?;
    let left = c.call_method1("_render_fixed_page", (&file,))?;
    let right = c.call_method0("_review_map_lines")?;
    let count = c
        .call_method1("_visual_diff_rows", (file,))?
        .get_item(0)?
        .len()?;
    let height = left
        .len()?
        .min(count.max(1).max(right.len()?.saturating_sub(1)));
    let result = PyList::empty(c.py());
    result.append(
        c.call_method0("_file_page_header")?
            .add(" │ ")?
            .add(right.get_item(0)?)?,
    )?;
    let blank = PyString::new(
        c.py(),
        &" ".repeat(
            c.getattr("reader")?
                .getattr("DIFF_COLUMN_CHARS")?
                .extract()?,
        ),
    );
    for i in 0..height {
        let row = left.get_item(i)?;
        let code = if row.is_truthy()? {
            row
        } else {
            blank.clone().into_any()
        };
        let cell = if i + 1 < right.len()? {
            Some(right.get_item(i + 1)?)
        } else {
            None
        };
        match cell {
            Some(text) if text.is_truthy()? => result.append(code.add(" │ ")?.add(text)?)?,
            _ => result.append(code.call_method0("rstrip")?)?,
        }
    }
    trace!("result=<{} private rows>", result.len());
    Ok(result)
}

/// Choose the label of a root directory or branch.
/// Parameters: path - checkout directory; branch - checkout branch; fallback - allow a full path.
/// Returns: readable label.
fn label<'py>(path: &Object<'py>, branch: &Object<'py>, fallback: bool) -> PyResult<Object<'py>> {
    trace!("path=<private> branch=<private> fallback={fallback}");
    let name = path.getattr("name")?;
    let result = if name.is_truthy()? {
        name
    } else if !fallback || branch.is_truthy()? {
        branch.clone()
    } else {
        path.str()?.into_any()
    };
    trace!("result=<private>");
    Ok(result)
}

/// Render coverage for the open checkout or the entire terminal.
/// Parameters: c - controller; facade - column settings; features - task feature lookup.
/// Returns: formatted sidebar rows.
#[pyfunction]
pub fn map_lines<'py>(
    c: &Object<'py>,
    facade: &Object<'py>,
    features: &Object<'py>,
) -> PyResult<Object<'py>> {
    trace!("c=<controller> facade=<module> features=<callback>");
    let ws = c.getattr("workspace")?;
    let files = ws.getattr("files")?;
    let has_files = files.is_truthy()?;
    let opened = PyDict::new(c.py());
    opened.set_item("files", files)?;
    let notices = if ws.getattr("push_files")?.is_truthy()? {
        vec![
            "After merging, the push patch differs from the task diff.",
            "Check [push] to verify what will be published.",
        ]
    } else {
        vec![]
    };
    opened.set_item("notices", notices)?;
    let first: usize = if has_files {
        c.call_method1("_file_number", (0,))?
            .get_item(0)?
            .extract()?
    } else {
        1
    };
    opened.set_item("first", first)?;
    let result = if has_files && c.call_method0("_multiple_cli_worktrees")?.is_truthy()? {
        c.call_method1("_cli_sidebar", (opened,))?
    } else {
        let root = ws.getattr("root")?;
        let name = label(&root, &ws.getattr("branch")?, true)?;
        let feature = if has_files {
            features
                .call1((c,))?
                .call_method1("get", (root.str()?, ""))?
        } else {
            PyString::new(c.py(), "").into_any()
        };
        let size = (
            facade.getattr("REVIEW_MAP_COLUMN_CHARS")?,
            c.call_method0("_visible_diff_rows")?,
        );
        c.getattr("checklist")?.call_method1(
            "checkout",
            (c.getattr("reader")?, opened, name, feature, size),
        )?
    };
    trace!("result=<{} private rows>", result.len()?);
    Ok(result)
}

/// Wrap checkout names and distinguish duplicate basenames using their parents.
/// Parameters: c - controller; facade - maximum header width.
/// Returns: checkout header rows.
#[pyfunction]
pub fn worktree_indicator<'py>(c: &Object<'py>, facade: &Object<'py>) -> PyResult<Lines<'py>> {
    trace!("c=<controller> facade=<module>");
    let py = c.py();
    let ws = c.getattr("workspace")?;
    let trees = ws.getattr("worktrees")?;
    let count = trees.len()?;
    let rows = PyList::empty(py);
    if count == 0 {
        let name = label(&ws.getattr("root")?, &ws.getattr("branch")?, false)?;
        rows.append(PyString::new(py, "Review worktree: ").add(name)?)?;
        trace!("result=<1 private row>");
        return Ok(rows);
    }
    let mut labels = Vec::with_capacity(count);
    let unique = PySet::empty(py)?;
    for item in trees.try_iter()? {
        let item = item?;
        let name = label(&item.getattr("path")?, &item.getattr("branch")?, true)?;
        unique.add(&name)?;
        labels.push(name);
    }
    let selected = c.getattr("worktree_index")?.extract::<isize>()?.max(0) as usize;
    let selected = selected.min(count - 1);
    let width: usize = facade
        .getattr("REVIEW_WORKTREE_INDICATOR_WIDTH")?
        .extract()?;
    let mut current =
        PyString::new(py, &format!("Review worktrees {}/{count}: ", selected + 1)).into_any();
    let kwargs = PyDict::new(py);
    kwargs.set_item("width", 32)?;
    for (i, mut name) in labels.into_iter().enumerate() {
        if unique.len() != count {
            let path = trees.get_item(i)?.getattr("path")?;
            name = path
                .getattr("parent")?
                .getattr("name")?
                .add("/")?
                .add(path.getattr("name")?)?;
        }
        let short = c.call_method("_short_review_path", (name,), Some(&kwargs))?;
        let entry = if i == selected {
            PyString::new(py, "▶ ").add(short)?
        } else {
            short
        };
        if i > 0 && current.len()? + 3 + entry.len()? > width {
            rows.append(current)?;
            current = PyString::new(py, "  ").add(entry)?;
        } else {
            current = current.add(if i == 0 { "" } else { " · " })?.add(entry)?;
        }
    }
    rows.append(current)?;
    trace!("result=<{} private rows>", rows.len());
    Ok(rows)
}
