//! Gives the Python service live review objects that own their state.
//!
//! No Python object may be touched while a state lock is held: another thread could hold the
//! interpreter lock and wait for the same state.

mod checklist;
mod settings;
mod clipboard;
mod device;
mod keyboard;
mod keymap;
mod pointer;
mod keyboards;
mod command_entry;
mod lookup;
mod saved;
mod prompt;
mod routing;
mod navigation;
mod loading;
mod advancement;
mod acceptance;
mod opening;
mod lifecycle;
mod editor;
mod time_fields;
mod time_popup;
mod timeline;
mod recurrence;
mod event_editor;
mod scheduler;
mod selection;
mod controller_state;
mod workspace;
mod resume;
mod screen;
mod display;
mod notes;
mod scope;
mod session;

use keyboard_workflows::review::reading::{Layout, Reading, Saved};
use keyboard_workflows::review::rows::{self, Request};
use keyboard_workflows::trace;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PySet, PyTuple};
use std::collections::{BTreeSet, HashMap};
use std::ffi::OsString;
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::sync::{Arc, Mutex, MutexGuard};

/// Cells in one row of the diff.
const WIDTH: usize = 140;
/// Cells before the text of a continuation row.
const INDENT: usize = 12;
/// Files whose rows stay in memory.
const CACHED_FILES: usize = 128;

type Line = (String, String, Option<u32>, Option<u32>);

/// The rows of one file, kept while the same file object is open.
pub(crate) struct Laid {
    file: Py<PyAny>,
    pub(crate) path: Vec<u8>,
    rows: Py<PyTuple>,
    owners: Py<PyTuple>,
    pub(crate) layout: Layout,
}

/// Reading position and rows of the open review.
#[pyclass(frozen)]
pub(crate) struct Reader {
    pub(crate) reading: Mutex<Reading>,
    laid: Mutex<HashMap<Vec<u8>, Arc<Laid>>>,
}

/// Lock state, which stays usable after a panic elsewhere.
///
/// Parameters: state - shared state.
/// Returns: the guard.
pub(crate) fn lock<T>(state: &Mutex<T>) -> MutexGuard<'_, T> {
    // Called for every key press, so it does not print.
    state.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

/// Read a file name as Git stores it.
///
/// Parameters: file - Python diff file.
/// Returns: its bytes.
pub(crate) fn path_of(file: &Bound<'_, PyAny>) -> PyResult<Vec<u8>> {
    // Called for every key press, so it does not print.
    Ok(file.getattr("path")?.extract::<OsString>()?.into_vec())
}

/// Give Python a file name.
///
/// Parameters: path - bytes from Git.
/// Returns: the name, with undecodable bytes kept.
fn name_of(path: &[u8]) -> OsString {
    // Called for every key press, so it does not print.
    OsString::from_vec(path.to_vec())
}

/// Lay out one file.
///
/// Parameters: file - Python diff file; path - its name.
/// Returns: its rows.
fn lay_out(file: &Bound<'_, PyAny>, path: Vec<u8>) -> PyResult<Laid> {
    trace!("lay_out: bytes={}", path.len());
    let py = file.py();
    let lines: Vec<Line> = file.getattr("lines")?.extract()?;
    let deleted = file.getattr("status")?.extract::<String>()? == "deleted";
    let binary = file.getattr("binary")?.extract::<bool>()? && !deleted;
    let count = lines.len();
    let starts = lines.iter().enumerate().filter(|(_, line)| line.0 == "hunk");
    let hunks = starts.map(|(index, _)| index).collect();
    let (rows, owners) = if binary {
        (vec!["▶ binary file changed".to_owned()], vec![0])
    } else {
        let mut request = Request {
            kinds: Vec::with_capacity(count),
            texts: Vec::with_capacity(count),
            old: Vec::with_capacity(count),
            new: Vec::with_capacity(count),
            width: WIDTH,
            indent: INDENT,
        };
        for (kind, text, old, new) in lines {
            request.kinds.push(kind);
            request.texts.push(text);
            request.old.push(old);
            request.new.push(new);
        }
        let result = py.allow_threads(|| rows::lay_out(&request));
        let result = result.map_err(PyValueError::new_err)?;
        (result.rows, result.owners)
    };
    let result = Laid {
        file: file.clone().unbind(),
        path,
        rows: PyTuple::new(py, rows)?.unbind(),
        owners: PyTuple::new(py, &owners)?.unbind(),
        layout: Layout { owners, hunks, lines: count },
    };
    trace!("lay_out: lines={count}");
    Ok(result)
}

impl Reader {
    /// Find the rows of a file, laying it out when it is new or was replaced.
    ///
    /// Parameters: file - Python diff file.
    /// Returns: its rows.
    pub(crate) fn laid(&self, file: &Bound<'_, PyAny>) -> PyResult<Arc<Laid>> {
        // Called for every key press, so it does not print.
        let path = path_of(file)?;
        let found = lock(&self.laid).get(&path).cloned();
        if let Some(found) = found.filter(|laid| laid.file.is(file)) {
            return Ok(found);
        }
        let result = Arc::new(lay_out(file, path.clone())?);
        // Old rows are Python objects, so they are released after the lock.
        let old = {
            let mut laid = lock(&self.laid);
            let full = laid.len() >= CACHED_FILES;
            let old = if full { std::mem::take(&mut *laid) } else { HashMap::new() };
            (old, laid.insert(path, result.clone()))
        };
        drop(old);
        Ok(result)
    }
}

#[pymethods]
impl Reader {
    /// Width used by the native row wrapper and every heading beside the checklist.
    #[classattr]
    const DIFF_COLUMN_CHARS: usize = WIDTH;

    /// Start at the first line of the first file.
    #[new]
    fn new() -> Self {
        trace!("Reader::new: parameters=none");
        let result = Self { reading: Mutex::default(), laid: Mutex::default() };
        trace!("Reader::new: result=Reader");
        result
    }

    /// The selected file, from zero.
    #[getter]
    fn file_index(&self) -> usize {
        lock(&self.reading).file
    }

    /// The selected diff line, from zero.
    #[getter]
    fn line_index(&self) -> usize {
        lock(&self.reading).line
    }

    /// The names of the reviewed files, as a new set.
    #[getter]
    fn reviewed_files<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PySet>> {
        let reviewed = lock(&self.reading).reviewed.clone();
        PySet::new(py, reviewed.iter().map(|path| name_of(path)))
    }

    /// The displayed pages of each file, as a new dictionary.
    #[getter]
    fn visited_pages(&self) -> HashMap<OsString, BTreeSet<usize>> {
        let visited = lock(&self.reading).visited.clone();
        visited.into_iter().map(|(path, pages)| (OsString::from_vec(path), pages)).collect()
    }

    /// Forget the read pages and files.
    fn clear(&self) {
        lock(&self.reading).clear();
    }

    /// Release the rows of a closed review.
    fn release(&self) {
        let old = std::mem::take(&mut *lock(&self.laid));
        drop(old);
    }

    /// Select a file from its first line.
    fn select(&self, file: usize) {
        lock(&self.reading).select(file);
    }

    /// Select a diff line.
    fn select_line(&self, line: usize) {
        lock(&self.reading).line = line;
    }

    /// Record one reviewed file.
    fn approve(&self, path: OsString) {
        lock(&self.reading).reviewed.insert(path.into_vec());
    }

    /// Record exactly these files as reviewed.
    fn approve_only(&self, paths: Vec<OsString>) {
        let paths = paths.into_iter().map(OsString::into_vec).collect();
        lock(&self.reading).reviewed = paths;
    }

    /// Whether a file is reviewed.
    fn is_reviewed(&self, path: OsString) -> bool {
        lock(&self.reading).reviewed.contains(path.as_os_str().as_bytes())
    }

    /// The displayed pages of one file.
    fn visited(&self, path: OsString) -> BTreeSet<usize> {
        let reading = lock(&self.reading);
        reading.visited.get(path.as_os_str().as_bytes()).cloned().unwrap_or_default()
    }

    /// The padded rows of a file and the diff line of each row.
    fn rows(&self, py: Python<'_>, file: &Bound<'_, PyAny>) -> PyResult<(Py<PyTuple>, Py<PyTuple>)> {
        let laid = self.laid(file)?;
        Ok((laid.rows.clone_ref(py), laid.owners.clone_ref(py)))
    }

    /// Count the pages of a file.
    fn page_count(&self, file: &Bound<'_, PyAny>, size: usize) -> PyResult<usize> {
        Ok(self.laid(file)?.layout.pages(size))
    }

    /// The first row, end row, number and count of the open page.
    fn page(&self, file: &Bound<'_, PyAny>, size: usize) -> PyResult<(usize, usize, usize, usize)> {
        let laid = self.laid(file)?;
        let page = lock(&self.reading).page(&laid.path, &laid.layout, size);
        Ok((page.start, page.end, page.number, page.count))
    }

    /// Open a page.
    fn open_page(&self, file: &Bound<'_, PyAny>, page: usize, size: usize) -> PyResult<()> {
        let laid = self.laid(file)?;
        lock(&self.reading).open_page(&laid.path, &laid.layout, page, size);
        Ok(())
    }

    /// Open the next or previous page.
    fn turn_page(&self, file: &Bound<'_, PyAny>, forward: bool, size: usize) -> PyResult<()> {
        let laid = self.laid(file)?;
        lock(&self.reading).turn_page(&laid.path, &laid.layout, forward, size);
        Ok(())
    }

    /// Move the selection by lines.
    fn move_line(&self, file: &Bound<'_, PyAny>, offset: isize) -> PyResult<()> {
        let laid = self.laid(file)?;
        lock(&self.reading).move_line(&laid.layout, offset);
        Ok(())
    }

    /// Select the next or previous hunk.
    fn jump_hunk(&self, file: &Bound<'_, PyAny>, forward: bool) -> PyResult<()> {
        let laid = self.laid(file)?;
        lock(&self.reading).jump_hunk(&laid.layout, forward);
        Ok(())
    }

    /// Record that the open page was displayed.
    fn mark(&self, file: &Bound<'_, PyAny>, size: usize) -> PyResult<()> {
        let laid = self.laid(file)?;
        lock(&self.reading).mark(&laid.path, &laid.layout, size);
        Ok(())
    }

    /// The first page that was not displayed.
    fn unseen(&self, file: &Bound<'_, PyAny>, size: usize) -> PyResult<Option<usize>> {
        let laid = self.laid(file)?;
        let result = lock(&self.reading).unseen(&laid.path, &laid.layout, size);
        Ok(result)
    }

    /// Return to a saved place in the current files.
    fn restore(
        &self,
        files: Vec<Bound<'_, PyAny>>,
        path: OsString,
        line: usize,
        reviewed: Vec<OsString>,
        visited: Vec<(OsString, Vec<usize>)>,
        size: usize,
    ) -> PyResult<()> {
        let laid = files.iter().map(|file| self.laid(file)).collect::<PyResult<Vec<_>>>()?;
        let saved = Saved {
            path: path.into_vec(),
            line,
            reviewed: reviewed.into_iter().map(OsString::into_vec).collect(),
            visited: visited
                .into_iter()
                .map(|(path, pages)| (path.into_vec(), pages.into_iter().collect()))
                .collect(),
        };
        let files: Vec<_> = laid.iter().map(|laid| (laid.path.clone(), &laid.layout)).collect();
        lock(&self.reading).restore(saved, &files, size);
        Ok(())
    }
}

/// Lay out one file without an open review.
///
/// Parameters: file - Python diff file.
/// Returns: its rows and the diff line of each row.
#[pyfunction]
fn visual_rows(file: &Bound<'_, PyAny>) -> PyResult<(Py<PyTuple>, Py<PyTuple>)> {
    trace!("visual_rows: parameters=file");
    let laid = lay_out(file, path_of(file)?)?;
    trace!("visual_rows: rows={}", laid.layout.lines);
    Ok((laid.rows, laid.owners))
}

/// Register the review objects.
///
/// Parameters: module - Python module.
/// Returns: none.
#[pymodule]
fn keyboard_review(module: &Bound<'_, PyModule>) -> PyResult<()> {
    trace!("keyboard_review: parameters=module");
    clipboard::register(module)?;
    scope::register(module)?;
    navigation::register(module)?;
    loading::register(module)?;
    advancement::register(module)?;
    acceptance::register(module)?;
    opening::register(module)?;
    lifecycle::register(module)?;
    editor::register(module)?;
    time_fields::register(module)?;
    time_popup::register(module)?;
    timeline::register(module)?;
    recurrence::register(module)?;
    event_editor::register(module)?;
    scheduler::register(module)?;
    selection::register(module)?;
    controller_state::register(module)?;
    workspace::register(module)?;
    resume::register(module)?;
    screen::register(module)?;
    display::register(module)?;
    notes::register(module)?;
    settings::register(module)?;
    session::register(module)?;
    module.add_class::<Reader>()?;
    module.add_function(wrap_pyfunction!(routing::route_review, module)?)?;
    module.add_function(wrap_pyfunction!(pointer::wheel_devices, module)?)?;
    module.add_function(wrap_pyfunction!(keyboards::keyboard_candidates, module)?)?;
    module.add_function(wrap_pyfunction!(keyboards::rank_keyboards, module)?)?;
    module.add_function(wrap_pyfunction!(keyboards::prefer_keyboards, module)?)?;
    module.add_function(wrap_pyfunction!(device::device_score, module)?)?;
    module.add_function(wrap_pyfunction!(device::merge_keys, module)?)?;
    module.add_function(wrap_pyfunction!(device::section_keys, module)?)?;
    module.add_function(wrap_pyfunction!(device::section_strokes, module)?)?;
    module.add_class::<keyboard::Translation>()?;
    module.add_class::<command_entry::CommandEntry>()?;
    module.add_class::<saved::SavedCommands>()?;
    module.add_function(wrap_pyfunction!(lookup::lookup_key, module)?)?;
    module.add_function(wrap_pyfunction!(lookup::move_search, module)?)?;
    module.add_function(wrap_pyfunction!(command_entry::command_character, module)?)?;
    module.add_function(wrap_pyfunction!(keymap::key_symbol, module)?)?;
    module.add_function(wrap_pyfunction!(keymap::parse_keymap, module)?)?;
    module.add_function(wrap_pyfunction!(keyboard::primary_layout, module)?)?;
    module.add_function(wrap_pyfunction!(keyboard::nordic_keymap, module)?)?;
    module.add_class::<checklist::Checklist>()?;
    module.add_function(wrap_pyfunction!(prompt::empty_review, module)?)?;
    module.add_function(wrap_pyfunction!(prompt::close_prompt, module)?)?;
    module.add_function(wrap_pyfunction!(visual_rows, module)?)?;
    trace!("keyboard_review: result=()");
    Ok(())
}
