//! Expose saved command state to the hotkey service without serializing every search.
use keyboard_workflows::{hotkey::saved::Commands, trace};
use pyo3::exceptions::PyOSError;
use pyo3::prelude::*;
use std::path::PathBuf;

type Row = (String, String, Option<String>, f64, Option<f64>);

#[pyclass]
pub struct SavedCommands {
    path: PathBuf,
    commands: Commands,
}

#[pymethods]
impl SavedCommands {
    /// Load command state using the host's variable and home path expansion.
    /// Parameters: path - runtime file; normalize - path callback; warn - console message callback.
    /// Returns: store with valid rows or an empty list after a read error.
    #[new]
    fn new(path: PathBuf, normalize: &Bound<'_, PyAny>, warn: &Bound<'_, PyAny>) -> PyResult<Self> {
        trace!(
            "SavedCommands: path={} normalize=<callback> warn=<callback>",
            path.display()
        );
        let commands = match Commands::load(&path, |text| {
            normalize
                .call1((text,))
                .and_then(|value| value.extract())
                .map_err(|error| error.to_string())
        }) {
            Ok(commands) => commands,
            Err(error) => {
                warn.call1((format!(
                    "Saved command file {} unreadable, starting fresh: {error}",
                    path.display()
                ),))?;
                Commands::default()
            }
        };
        trace!("SavedCommands: result=<private store>");
        Ok(Self { path, commands })
    }

    /// Persist one command change without holding the interpreter during disk I/O.
    /// Parameters: self - store; py - interpreter; command - private shell text; scope - visibility; project - normalized path; timestamp - Unix time; used - selection flag.
    /// Returns: whether a record changed.
    #[pyo3(signature=(command,scope,project,timestamp,used))]
    fn update(
        &mut self,
        py: Python<'_>,
        command: String,
        scope: String,
        project: Option<String>,
        timestamp: f64,
        used: bool,
    ) -> PyResult<bool> {
        trace!("SavedCommands::update: self=<store> py=<interpreter> command=<private> scope={scope} project=<path> timestamp={timestamp} used={used}");
        let result = py
            .allow_threads(|| {
                self.commands
                    .update(&self.path, &command, &scope, project, timestamp, used)
            })
            .map_err(PyOSError::new_err)?;
        trace!("SavedCommands::update: result={result}");
        Ok(result)
    }

    /// Return only matching records to the overlay.
    /// Parameters: self - store; query - private substring; project - normalized directory.
    /// Returns: visible command rows.
    #[pyo3(signature=(query,project))]
    fn search(&self, query: &str, project: Option<&str>) -> Vec<Row> {
        trace!("SavedCommands::search: self=<store> query=<private> project=<path>");
        let result: Vec<_> = self
            .commands
            .search(query, project)
            .into_iter()
            .map(|row| {
                (
                    row.command.clone(),
                    row.scope.clone(),
                    row.project_path.clone(),
                    row.saved_at,
                    row.last_used_at,
                )
            })
            .collect();
        trace!(
            "SavedCommands::search: result=<{} private rows>",
            result.len()
        );
        result
    }
}
