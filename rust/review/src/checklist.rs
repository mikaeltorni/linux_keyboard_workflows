//! Draws the review map for the Python service and keeps its scrolled position.

use crate::{lock, path_of, Reader};
use keyboard_workflows::review::map::{self, Checkout, File, Files, View};
use keyboard_workflows::trace;
use pyo3::prelude::*;
use std::collections::{BTreeSet, HashMap, HashSet};
use std::ffi::{OsStr, OsString};
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::sync::Mutex;

/// Rows moved for each wheel notch.
const NOTCH: usize = 5;

/// The session, checkout and file a scrolled position belongs to.
type Selection = (usize, OsString, usize);

/// What the service knows about one checkout.
#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct Known<'py> {
    path: PathBuf,
    feature: String,
    published: bool,
    /// Whether Git has answered.
    loaded: bool,
    names: Option<Vec<OsString>>,
    reviewed: HashSet<OsString>,
    /// Changed files with their row counts, when already measured.
    changes: Option<Vec<Bound<'py, PyAny>>>,
    /// The number of its first file.
    first: usize,
    /// Pages shown earlier, by file name.
    seen: HashMap<OsString, Vec<usize>>,
}

/// The counts of a changed file in another checkout.
#[derive(FromPyObject)]
struct Delta<'py> {
    path: (Bound<'py, PyAny>, OsString),
    additions: i64,
    deletions: i64,
    binary: bool,
    rows: usize,
}

/// The files of the open checkout.
#[derive(FromPyObject)]
#[pyo3(from_item_all)]
struct Open<'py> {
    files: Vec<Bound<'py, PyAny>>,
    notices: Vec<String>,
    /// The number of its first file.
    first: usize,
}

/// Write a name for the screen, with a mark for each undecodable byte.
///
/// Parameters: name - name from Git.
/// Returns: printable text.
fn shown(name: &OsStr) -> String {
    // Called for every key press, so it does not print.
    name.to_string_lossy().into_owned()
}

/// Measure one file of the open checkout.
///
/// Parameters: reader - reading position; open - its files; index - file; size - rows on a page.
/// Returns: the file with its coverage.
fn open_file(reader: &Reader, open: &Open, index: usize, size: usize) -> PyResult<File> {
    // Called for every key press, so it does not print.
    let file = &open.files[index];
    let laid = reader.laid(file)?;
    let (additions, deletions) = (file.getattr("additions")?.extract()?, file.getattr("deletions")?.extract()?);
    let binary = file.getattr("binary")?.extract()?;
    let reading = lock(&reader.reading);
    Ok(File {
        name: shown(OsStr::from_bytes(&laid.path)),
        number: open.first + index,
        additions,
        deletions,
        binary,
        pages: laid.layout.pages(size),
        seen: reading.visited.get(&laid.path).cloned().unwrap_or_default(),
        reviewed: reading.reviewed.contains(&laid.path),
        selected: index == reading.file,
    })
}

/// Measure one file of another checkout.
///
/// Parameters: known - checkout; index - file; size - rows on a page.
/// Returns: the file with its saved coverage.
fn other_file(known: &Known, index: usize, size: usize) -> PyResult<File> {
    // Called for every key press, so it does not print.
    let delta: Delta = known.changes.as_ref().expect("measured checkout")[index].extract()?;
    let name = delta.path.1;
    let pages = delta.rows.div_ceil(size.max(1)).max(1);
    let reviewed = known.reviewed.contains(&name);
    let seen: BTreeSet<_> = if reviewed {
        (0..pages).collect()
    } else {
        known.seen.get(&name).into_iter().flatten().copied().filter(|page| *page < pages).collect()
    };
    Ok(File {
        name: shown(&name),
        number: known.first + index,
        additions: delta.additions,
        deletions: delta.deletions,
        binary: delta.binary,
        pages,
        seen,
        reviewed,
        selected: false,
    })
}

/// Count the reviewed files of the open checkout.
///
/// Parameters: reader - reading position; files - Python diff files.
/// Returns: the count.
fn reviewed_count(reader: &Reader, files: &[Bound<PyAny>]) -> PyResult<usize> {
    // Called for every key press, so it does not print.
    let paths = files.iter().map(path_of).collect::<PyResult<Vec<_>>>()?;
    let reading = lock(&reader.reading);
    Ok(paths.iter().filter(|path| reading.reviewed.contains(*path)).count())
}

/// The review map beside the diff.
#[pyclass(frozen)]
pub struct Checklist {
    /// The first visible row, and the selection it was scrolled for.
    scrolled: Mutex<(usize, Option<Selection>)>,
}

#[pymethods]
impl Checklist {
    /// Start without a scrolled position.
    #[new]
    fn new() -> Self {
        trace!("Checklist::new: parameters=none");
        let result = Self { scrolled: Mutex::default() };
        trace!("Checklist::new: result=Checklist");
        result
    }

    /// Scroll the checkout list without moving the selection.
    fn scroll(&self, down: bool, selection: Selection) {
        let mut scrolled = lock(&self.scrolled);
        let row = if down { scrolled.0 + NOTCH } else { scrolled.0.saturating_sub(NOTCH) };
        *scrolled = (row, Some(selection));
    }

    /// Draw every checkout of the task. `size` is the number of (width, height, page rows).
    fn checkouts(
        &self,
        reader: &Reader,
        checkouts: Vec<Known>,
        selection: Selection,
        selected: usize,
        open: Option<Open>,
        size: (usize, usize, usize),
    ) -> PyResult<Vec<String>> {
        let (width, height, page) = size;
        let open = open.filter(|open| !open.files.is_empty());
        let mut list = Vec::with_capacity(checkouts.len());
        for (index, known) in checkouts.iter().enumerate() {
            let shown_files = open.as_ref().filter(|_| index == selected);
            let complete = match (shown_files, &known.names) {
                (Some(open), _) => reviewed_count(reader, &open.files)? == open.files.len(),
                (None, Some(names)) => !names.is_empty() && names.iter().all(|name| known.reviewed.contains(name)),
                (None, None) => false,
            };
            let files = match (shown_files, &known.changes, &known.names) {
                (Some(open), ..) => Files::Rows(open.notices.clone(), open.files.len()),
                (_, Some(changes), _) if !changes.is_empty() => Files::Rows(vec![], changes.len()),
                (.., Some(names)) => {
                    Files::Names(names.iter().map(|name| (shown(name), known.reviewed.contains(name))).collect())
                }
                _ if known.loaded => Files::Unavailable,
                _ => Files::Loading,
            };
            let parts = known.path.iter().map(shown).collect();
            let feature = known.feature.clone();
            list.push(Checkout { parts, feature, published: known.published, complete, files });
        }
        let requested = {
            let scrolled = lock(&self.scrolled);
            (scrolled.1.as_ref() == Some(&selection)).then_some(scrolled.0)
        };
        let file = open.as_ref().map(|_| lock(&reader.reading).file);
        let view = View { selected, file, width, height, requested };
        let (rows, offset) = map::list(&list, view, |checkout, index| match &open {
            Some(open) if checkout == selected => open_file(reader, open, index, page),
            _ => other_file(&checkouts[checkout], index, page),
        })?;
        lock(&self.scrolled).0 = offset;
        Ok(rows)
    }

    /// Draw the only checkout of a task around its selected file. `size` is (width, height).
    fn checkout(
        &self,
        reader: &Reader,
        open: Open,
        label: OsString,
        feature: &str,
        size: (usize, usize),
    ) -> PyResult<Vec<String>> {
        let (width, height) = size;
        let count = open.files.len();
        let done = reviewed_count(reader, &open.files)?;
        let plain = |text: String| map::color(&text, false);
        let mut rows = vec![plain(format!("REVIEW MAP   ✓ {done}/{count} reviewed    ● seen  ○ unseen"))];
        if count == 0 {
            return Ok(rows);
        }
        rows.push(map::title(&shown(&label), width, true, done == count, false));
        if !feature.is_empty() {
            rows.push(plain(format!("    Feature: {feature}")));
        }
        rows.extend(open.notices.iter().cloned().map(plain));
        let slots = height.saturating_sub(rows.len() + 2).max(1);
        let selected = lock(&reader.reading).file;
        let start = selected.saturating_sub(slots / 2).min(count.saturating_sub(slots));
        let end = (start + slots).min(count);
        if start > 0 {
            rows.push(plain(format!("    ↑ {start} files")));
        }
        for index in start..end {
            rows.push(map::file_row(&open_file(reader, &open, index, height)?, width));
        }
        if end < count {
            rows.push(plain(format!("    ↓ {} files", count - end)));
        }
        rows.truncate(height);
        Ok(rows)
    }
}
