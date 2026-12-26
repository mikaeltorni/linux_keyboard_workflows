//! The command overlay owns each submitted command until the router consumes it.
use keyboard_workflows::trace;
use pyo3::prelude::*;
use pyo3::types::PyDict;

type Decision = (bool, Option<Py<PyAny>>, Option<Vec<i32>>);

#[pyclass]
pub struct CommandEntry {
    #[pyo3(get, set)]
    active: bool,
    #[pyo3(get)]
    awaiting: bool,
    translator: Py<PyAny>,
    overlay: Py<PyAny>,
    editor: Py<PyAny>,
    sound: Option<Py<PyAny>>,
    announce: Py<PyAny>,
    binding: Option<Py<PyAny>>,
    submitted: Option<Py<PyAny>>,
    prompt: Option<Py<PyAny>>,
    status: String,
}

#[pymethods]
impl CommandEntry {
    /// Start with an inactive editor and no pending command.
    /// Parameters: translator - keyboard layout; overlay - display; editor - native line editor adapter; announce - console callback; sound - optional audio player.
    /// Returns: command overlay state.
    #[new]
    #[pyo3(signature=(translator, overlay, editor, announce, sound=None))]
    fn new(
        translator: Py<PyAny>,
        overlay: Py<PyAny>,
        editor: Py<PyAny>,
        announce: Py<PyAny>,
        sound: Option<Py<PyAny>>,
    ) -> Self {
        trace!("CommandEntry: translator=<layout> overlay=<display> editor=<editor> announce=<callback> sound={}",sound.is_some());
        let result = Self {
            active: false,
            awaiting: false,
            translator,
            overlay,
            editor,
            sound,
            announce,
            binding: None,
            submitted: None,
            prompt: None,
            status: String::new(),
        };
        trace!("CommandEntry: result=<inactive>");
        result
    }

    /// Show the matched shortcut's editor.
    /// Parameters: self - command state; py - interpreter; binding - matched shortcut.
    /// Returns: consumed event.
    fn enter(&mut self, py: Python<'_>, binding: &Bound<'_, PyAny>) -> PyResult<Decision> {
        trace!("enter: self=<state> py=<interpreter> binding=<shortcut>");
        self.active = true;
        self.editor.call_method0(py, "reset")?;
        self.binding = Some(binding.clone().unbind());
        if let Some(player) = &self.sound {
            let sound = binding.getattr("sound")?;
            if sound.is_truthy()? {
                player.call_method1(py, "play", (sound,))?;
            }
        }
        let overlay = self.overlay.bind(py);
        overlay.call_method1("set_color", (binding.getattr("overlay_color")?,))?;
        let options = PyDict::new(py);
        options.set_item("centered", true)?;
        overlay.call_method("show", ("",), Some(&options))?;
        let sequence = binding.getattr("sequence")?;
        self.announce.call1(
            py,
            (format!(
                "§{sequence} command editor open. Type a command and press Enter (Esc cancels)."
            ),),
        )?;
        trace!("enter: result=(false,None,None)");
        Ok((false, None, None))
    }

    /// Route releases, editing shortcuts, submissions and async cancellation.
    /// Parameters: self - command state; py - interpreter; event - input; shift_down - held shifts; ctrl_down - control flag; caps_lock - caps flag; forwarded_down - desktop keys; forward - release callback.
    /// Returns: event forwarding and optional submitted shortcut.
    #[pyo3(signature=(event,shift_down,ctrl_down=false,caps_lock=false,forwarded_down=None,forward=None))]
    #[allow(clippy::too_many_arguments)]
    fn handle(
        &mut self,
        py: Python<'_>,
        event: &Bound<'_, PyAny>,
        shift_down: &Bound<'_, PyAny>,
        ctrl_down: bool,
        caps_lock: bool,
        forwarded_down: Option<&Bound<'_, PyAny>>,
        forward: Option<&Bound<'_, PyAny>>,
    ) -> PyResult<Decision> {
        trace!("handle: self=<state> py=<interpreter> event=<private> shift_down={shift_down:?} ctrl_down={ctrl_down} caps_lock={caps_lock} forwarded_down=<private> forward={}",forward.is_some());
        let code: i32 = event.getattr("code")?.extract()?;
        let mut result = (false, None, None);
        if event.getattr("value")?.extract::<i32>()? == 0 {
            if let (Some(keys), Some(callback)) = (forwarded_down, forward) {
                if keys.contains(code)? {
                    result = callback.call1((event,))?.extract()?;
                }
            }
        } else if self.awaiting {
            if code == 1 {
                self.finish_awaiting(py)?;
            }
        } else if matches!(code, 28 | 96) {
            result.1 = self.submit(py)?;
        } else if code == 1 {
            self.reset(py)?;
        } else {
            let editor = self.editor.bind(py);
            let mut changed = editor
                .call_method1("apply_editing_key", (code, ctrl_down))?
                .is_truthy()?;
            if !changed && !ctrl_down {
                let text = command_character(
                    self.translator.bind(py),
                    code,
                    shift_down.is_truthy()?,
                    caps_lock,
                )?;
                if text.is_truthy()? {
                    editor.call_method1("insert", (text,))?;
                    changed = true;
                }
            }
            if changed {
                self.refresh(py)?;
            }
        }
        trace!(
            "handle: result=({},binding={},flush={:?})",
            result.0,
            result.1.is_some(),
            result.2
        );
        Ok(result)
    }

    /// Take the command once even when the editor has been hidden.
    /// Parameters: self - command state.
    /// Returns: optional submitted text.
    fn consume_submitted_command(&mut self) -> Option<Py<PyAny>> {
        trace!("consume_submitted_command: self=<state>");
        let result = self.submitted.take();
        trace!(
            "consume_submitted_command: result=<private:{}>",
            result.is_some()
        );
        result
    }

    /// Change the status below the prompt.
    /// Parameters: self - command state; py - interpreter; status - private status text.
    /// Returns: None.
    fn set_status(&mut self, py: Python<'_>, status: String) -> PyResult<()> {
        trace!("set_status: self=<state> py=<interpreter> status=<private>");
        self.status = status;
        if self.active || self.awaiting {
            self.refresh(py)?;
        }
        trace!("set_status: result=()");
        Ok(())
    }

    /// Freeze a submitted prompt until completion.
    /// Parameters: self - command state; py - interpreter; prompt - submitted text; status - progress message.
    /// Returns: None.
    fn _enter_awaiting(
        &mut self,
        py: Python<'_>,
        prompt: Py<PyAny>,
        status: String,
    ) -> PyResult<()> {
        trace!("_enter_awaiting: self=<state> py=<interpreter> prompt=<private> status=<private>");
        self.awaiting = true;
        self.prompt = Some(prompt);
        self.status = status;
        self.editor.call_method0(py, "reset")?;
        self.refresh(py)?;
        trace!("_enter_awaiting: result=()");
        Ok(())
    }

    /// Clear the prompt and finish async entry.
    /// Parameters: self - command state; py - interpreter.
    /// Returns: None.
    fn finish_awaiting(&mut self, py: Python<'_>) -> PyResult<()> {
        trace!("finish_awaiting: self=<state> py=<interpreter>");
        self.awaiting = false;
        self.prompt = None;
        self.status.clear();
        self.reset(py)?;
        trace!("finish_awaiting: result=()");
        Ok(())
    }

    /// Hide the editor while keeping any submitted text for the consumer.
    /// Parameters: self - command state; py - interpreter.
    /// Returns: None.
    fn reset(&mut self, py: Python<'_>) -> PyResult<()> {
        trace!("reset: self=<state> py=<interpreter>");
        if self.active || self.awaiting {
            self.active = false;
            self.awaiting = false;
            self.editor.call_method0(py, "reset")?;
            self.prompt = None;
            self.status.clear();
            self.binding = None;
            self.overlay.call_method1(py, "set_color", (py.None(),))?;
            self.overlay.call_method0(py, "hide")?;
        }
        trace!("reset: result=()");
        Ok(())
    }

    /// Format the editor or frozen prompt and optional status.
    /// Parameters: self - command state; py - interpreter.
    /// Returns: private display text.
    fn _render(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        trace!("_render: self=<state> py=<interpreter>");
        let body = match &self.prompt {
            Some(prompt) => prompt.clone_ref(py),
            None => self.editor.call_method0(py, "render")?,
        };
        let result = if self.status.is_empty() {
            body
        } else {
            body.call_method1(py, "__add__", (format!("\n{}", self.status),))?
        };
        trace!("_render: result=<private>");
        Ok(result)
    }
}

impl CommandEntry {
    /// Save a nonempty command and retain the overlay only for async actions.
    /// Parameters: self - command state; py - interpreter.
    /// Returns: shortcut to execute, if present.
    fn submit(&mut self, py: Python<'_>) -> PyResult<Option<Py<PyAny>>> {
        trace!("submit: self=<state> py=<interpreter>");
        let text = self.editor.getattr(py, "buffer")?;
        let result = self.binding.as_ref().map(|binding| binding.clone_ref(py));
        let result = if text.bind(py).is_truthy()? {
            result
        } else {
            None
        };
        if let Some(binding) = &result {
            self.submitted = Some(text.clone_ref(py));
            if binding.bind(py).getattr("action")?.eq("api_command")? {
                self._enter_awaiting(py, text, "§ac: generating…".into())?;
            } else {
                self.reset(py)?;
            }
        } else {
            self.reset(py)?;
        }
        trace!("submit: result=<binding:{}>", result.is_some());
        Ok(result)
    }

    /// Refresh the overlay from its current state.
    /// Parameters: self - command state; py - interpreter.
    /// Returns: None.
    fn refresh(&self, py: Python<'_>) -> PyResult<()> {
        trace!("refresh: self=<state> py=<interpreter>");
        self.overlay
            .call_method1(py, "update", (self._render(py)?,))?;
        trace!("refresh: result=()");
        Ok(())
    }
}

/// Apply Shift and Caps Lock to the configured layout, preserving Unicode case behavior.
/// Parameters: translator - keyboard layout; code - input key; shift - held shift flag; caps - caps lock flag.
/// Returns: text ready for insertion or None.
#[pyfunction]
pub fn command_character<'py>(
    translator: &Bound<'py, PyAny>,
    code: i32,
    shift: bool,
    caps: bool,
) -> PyResult<Bound<'py, PyAny>> {
    trace!("command_character: translator=<layout> code=<private> shift={shift} caps={caps}");
    let base = translator.call_method1("keycode_to_char", (code,))?;
    let shifted = translator.call_method1("keycode_to_shifted_char", (code,))?;
    let result = if caps && !base.is_none() && base.call_method0("isalpha")?.is_truthy()? {
        if shift {
            base
        } else if shifted.is_none() {
            base.call_method0("upper")?
        } else {
            shifted
        }
    } else if shift && shifted.is_truthy()? {
        shifted
    } else {
        base
    };
    trace!("command_character: result=<private>");
    Ok(result)
}
