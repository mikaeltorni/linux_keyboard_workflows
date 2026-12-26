//! Try providers in order, preserving successful empty selections.
use keyboard_workflows::trace;
use pyo3::exceptions::PyException;
use pyo3::prelude::*;

#[pyclass(frozen)]
pub(super) struct Clipboard {
    read: Py<PyAny>,
    write: Py<PyAny>,
    executor: Py<PyAny>,
    show: Py<PyAny>,
}

/// Keep failures local to one provider and stop on the first successful result.
/// Parameters: strategies - ordered attempts; writing - invoke writers rather than readers.
/// Returns: successful reply if any and labels for earlier failed attempts.
fn attempt<'py>(
    strategies: &Bound<'py, PyAny>,
    writing: bool,
) -> PyResult<(Option<Bound<'py, PyAny>>, Vec<String>)> {
    trace!("attempt: strategies=<callbacks> writing={writing}");
    let mut failures = Vec::new();
    let mut success = None;
    for strategy in strategies.try_iter()? {
        let item = strategy?;
        let reason = match item.call_method0(if writing { "writer" } else { "reader" }) {
            Ok(reply)
                if if writing {
                    reply.is_truthy()?
                } else {
                    !reply.is_none()
                } =>
            {
                success = Some(reply);
                break;
            }
            Ok(_) => "missing",
            Err(error) if error.is_instance_of::<PyException>(item.py()) => "error",
            Err(error) => return Err(error),
        };
        let name = item.getattr("name")?.extract::<String>()?;
        failures.push(format!("{name}:{reason}"));
    }
    trace!("attempt: result=<redacted> failures={failures:?}");
    Ok((success, failures))
}

#[pymethods]
impl Clipboard {
    /// Retain the supplied builders, command executor and visible warning sink.
    /// Parameters: read - reader builder; write - writer builder; executor - command callbacks; show - console function.
    /// Returns: clipboard operation owner.
    #[new]
    fn new(read: Py<PyAny>, write: Py<PyAny>, executor: Py<PyAny>, show: Py<PyAny>) -> Self {
        trace!("new: read=<builder> write=<builder> executor=<commands> show=<callback>");
        let result = Self {
            read,
            write,
            executor,
            show,
        };
        trace!("new: result=<clipboard>");
        result
    }

    /// Read the first available clipboard.
    /// Parameters: self - manager; py - interpreter.
    /// Returns: text or None after notifying the user.
    fn read_text(&self, py: Python<'_>) -> PyResult<Option<String>> {
        trace!("read_text: self=<clipboard> py=<interpreter>");
        let reader = self.executor.bind(py).getattr("read_command")?;
        let strategies = self.read.bind(py).call_method1("build_all", (reader,))?;
        let (result, failures) = self._try_read_strategies(&strategies)?;
        if result.is_none() {
            self._warn_read_failure(py, failures)?;
        }
        trace!("read_text: result=<redacted> success={}", result.is_some());
        Ok(result)
    }

    /// Publish UTF-8 text with the first working provider.
    /// Parameters: self - manager; text - clipboard content.
    /// Returns: true on success.
    fn write_text(&self, text: &Bound<'_, PyAny>) -> PyResult<bool> {
        trace!("write_text: self=<clipboard> text=<redacted>");
        let py = text.py();
        let writer = self.executor.bind(py).getattr("write_command")?;
        let strategies = self
            .write
            .bind(py)
            .call_method1("build_all", (text, writer))?;
        let (ok, failures) = self._try_write_strategies(&strategies)?;
        if !ok {
            self._warn_write_failure(py, failures)?;
        }
        trace!("write_text: result={ok}");
        Ok(ok)
    }

    /// Apply a caller-supplied sequence of readers.
    /// Parameters: self - manager; strategies - named readers.
    /// Returns: optional selected text and failed provider labels.
    fn _try_read_strategies(
        &self,
        strategies: &Bound<'_, PyAny>,
    ) -> PyResult<(Option<String>, Vec<String>)> {
        trace!("_try_read_strategies: self=<clipboard> strategies=<callbacks>");
        let (reply, failures) = attempt(strategies, false)?;
        let result = reply.map(|v| v.extract::<String>()).transpose()?;
        trace!("_try_read_strategies: result=<redacted> failures={failures:?}");
        Ok((result, failures))
    }

    /// Apply a caller-supplied sequence of writers.
    /// Parameters: self - manager; strategies - named writers.
    /// Returns: success and failed provider labels.
    fn _try_write_strategies(
        &self,
        strategies: &Bound<'_, PyAny>,
    ) -> PyResult<(bool, Vec<String>)> {
        trace!("_try_write_strategies: self=<clipboard> strategies=<callbacks>");
        let (reply, failures) = attempt(strategies, true)?;
        trace!(
            "_try_write_strategies: result={} failures={failures:?}",
            reply.is_some()
        );
        Ok((reply.is_some(), failures))
    }

    /// Report unavailable readers.
    /// Parameters: self - manager; py - interpreter; attempted - provider labels.
    /// Returns: None.
    fn _warn_read_failure(&self, py: Python<'_>, attempted: Vec<String>) -> PyResult<()> {
        trace!("_warn_read_failure: self=<clipboard> py=<interpreter> attempted={attempted:?}");
        self.show.call1(py,(format!("Warning: Could not read clipboard text (no compatible clipboard utility found). Tried: {}", attempted.join(", ")),))?;
        trace!("_warn_read_failure: result=()");
        Ok(())
    }

    /// Report unavailable writers.
    /// Parameters: self - manager; py - interpreter; attempted - provider labels.
    /// Returns: None.
    fn _warn_write_failure(&self, py: Python<'_>, attempted: Vec<String>) -> PyResult<()> {
        trace!("_warn_write_failure: self=<clipboard> py=<interpreter> attempted={attempted:?}");
        self.show.call1(py,(format!("Warning: Could not update clipboard text (no compatible clipboard utility found). Tried: {}", attempted.join(", ")),))?;
        trace!("_warn_write_failure: result=()");
        Ok(())
    }
}
