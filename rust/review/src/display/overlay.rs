//! Resolve overlay payloads at the measured character width.
use super::{trace, Obj};
use pyo3::{
    prelude::*,
    types::{IntoPyDict, PyDict},
};

struct Layout<'py> {
    f: Obj<'py>,
    width: usize,
    lines: Vec<String>,
    ages: Bound<'py, PyDict>,
    expand: bool,
    graph: Option<Obj<'py>>,
}

impl Layout<'_> {
    /// Expand a standalone project graph or compose it with a block of bars.
    /// Parameters: self - current overlay; graph - counts and optional runtime; rows - footer lines; block - measured width; indent - standalone row indentation.
    /// Returns: None.
    fn graph_lines(
        &mut self,
        graph: Option<&Obj>,
        rows: Vec<String>,
        block: usize,
        indent: Option<&Obj>,
    ) -> PyResult<()> {
        trace!("self=<layout> graph=<private> rows=<private> block={block} indent={indent:?}");
        let py = self.f.py();
        let kw = PyDict::new(py);
        kw.set_item("wrap_char_count", self.width)?;
        let mut commits = py.None().into_bound(py);
        if let Some(counts) = graph {
            commits = counts.get_item(0)?;
            for (i, name) in ["star_counts", "token_counts", "loss_counts"]
                .iter()
                .enumerate()
            {
                kw.set_item(*name, counts.get_item(i + 1)?)?;
            }
        } else {
            for name in ["star_counts", "token_counts", "loss_counts"] {
                kw.set_item(name, py.None())?;
            }
        }
        let rendered = if let Some(pad) = indent {
            kw.set_item("indent", pad)?;
            self.f
                .call_method("expand_commit_graph_row_lines", (commits,), Some(&kw))?
        } else {
            kw.set_item(
                "runtime_cells",
                match &self.graph {
                    Some(g) => g.get_item(1)?,
                    None => PyDict::new(py).into_any(),
                },
            )?;
            kw.set_item("block_width", block)?;
            self.f.call_method(
                "_compose_completion_footer_with_graph",
                (rows, commits),
                Some(&kw),
            )?
        };
        self.lines.extend(rendered.extract::<Vec<String>>()?);
        trace!("result=()");
        Ok(())
    }

    /// Determine if a paragraph starts a footer or continues one.
    /// Parameters: self - layout; row - encoded text.
    /// Returns: header and footer flags.
    fn footer_kind(&self, row: &str) -> PyResult<(bool, bool)> {
        trace!("self=<layout> row=<private>");
        let header = row.starts_with(
            &self
                .f
                .getattr("COMPLETION_FOOTER_HEADER_MARKER")?
                .to_string(),
        );
        let footer = header
            || self
                .f
                .call_method1("_is_completion_footer_line", (row,))?
                .is_truthy()?;
        trace!("result=({header},{footer})");
        Ok((header, footer))
    }

    /// Repack one complete group at the actual width.
    /// Parameters: self - layout; rows - remaining text; header - first row is a heading.
    /// Returns: consumed paragraphs.
    fn footer(&mut self, rows: &[&str], header: bool) -> PyResult<usize> {
        trace!("self=<layout> rows=<private> header={header}");
        let f = &self.f;
        let mut end = usize::from(header);
        while end < rows.len()
            && f.call_method1("_is_completion_footer_line", (rows[end],))?
                .is_truthy()?
        {
            end += 1;
        }
        let bars = &rows[usize::from(header)..end];
        let counts = self.graph.as_ref().map(|g| g.get_item(0)).transpose()?;
        let runtime = match &self.graph {
            Some(g) => g.get_item(1)?,
            None => PyDict::new(f.py()).into_any(),
        };
        let kw = PyDict::new(f.py());
        kw.set_item("graph_present", counts.is_some())?;
        kw.set_item(
            "runtime_width",
            f.call_method1("_runtime_lane_width", (runtime,))?,
        )?;
        kw.set_item("loss_width", 0)?;
        if let Some(g) = &counts {
            if g.get_item(3)?.is_truthy()? {
                kw.set_item("loss_width", f.getattr("_STAR_LOSS_LANE_WIDTH")?)?;
            }
        }
        let budget = f.call_method("completion_footer_status_budget", (self.width,), Some(&kw))?;
        let packed = f
            .call_method1("_repack_completion_footer_lines", (bars, &budget))?
            .extract()?;
        let kw = [("budget", budget)].into_py_dict(f.py())?;
        let block = f
            .call_method("completion_footer_block_width", (bars,), Some(&kw))?
            .extract()?;
        if header {
            self.lines.push(
                f.call_method1("_recenter_completion_footer_header", (rows[0], self.width))?
                    .extract()?,
            );
        }
        self.graph_lines(counts.as_ref(), packed, block, None)?;
        self.graph = None;
        trace!("result={end}");
        Ok(end)
    }

    /// Expand a graph payload and retain activity awaiting a footer.
    /// Parameters: self - layout; row - encoded text; next - following paragraph.
    /// Returns: whether a payload was decoded.
    fn activity(&mut self, row: &str, next: &str) -> PyResult<bool> {
        trace!("self=<layout> row=<private> next=<private>");
        let mut consumed = false;
        if row.starts_with(&self.f.getattr("COMMIT_GRAPH_PAYLOAD_MARKER")?.to_string()) {
            let graph = self
                .f
                .call_method1("_decode_commit_graph_payload", (row,))?;
            if !graph.is_none() {
                let counts = graph.get_item(0)?;
                let standalone = (graph.get_item(1)?.is_truthy()?
                    || counts.get_item(3)?.is_truthy()?)
                    && !self.footer_kind(next)?.1;
                self.graph = Some(graph);
                if standalone {
                    self.graph_lines(Some(&counts), vec![], 0, None)?;
                    self.graph = None;
                }
                consumed = true;
            }
        }
        if !consumed
            && row.starts_with(
                &self
                    .f
                    .getattr("COMMIT_GRAPH_ROW_PAYLOAD_MARKER")?
                    .to_string(),
            )
        {
            let graph = self.f.call_method1("_decode_commit_graph_row", (row,))?;
            if !graph.is_none() {
                self.graph_lines(
                    Some(&graph.get_item(1)?),
                    vec![],
                    0,
                    Some(&graph.get_item(0)?),
                )?;
                consumed = true;
            }
        }
        trace!("result={consumed}");
        Ok(consumed)
    }

    /// Expand catalog grids and calendar payloads.
    /// Parameters: self - layout; row - encoded paragraph.
    /// Returns: whether the row was handled.
    fn panel(&mut self, row: &str) -> PyResult<bool> {
        trace!("self=<layout> row=<private>");
        let f = &self.f;
        let cells = f.call_method1("_cells_from_catalog_payload", (row,))?;
        let mut consumed = true;
        if !cells.is_none() {
            let kw = [("width", self.width)].into_py_dict(f.py())?;
            self.lines.extend(
                f.call_method("pack_display_columns", (cells,), Some(&kw))?
                    .extract::<Vec<String>>()?,
            );
        } else {
            let frame = f.call_method1("_frame_from_timeline_payload", (row,))?;
            if frame.is_none() {
                consumed = false;
            } else {
                let items = frame.getattr("items")?;
                let kw = PyDict::new(f.py());
                kw.set_item("direction", frame.getattr("direction")?)?;
                kw.set_item("hours", frame.getattr("hours")?)?;
                kw.set_item("show_empty", !items.is_truthy()?)?;
                let rendered = f
                    .call_method("format_event_timeline", (items, self.width), Some(&kw))?
                    .extract::<String>()?;
                if !rendered.is_empty() {
                    self.lines.extend(rendered.split('\n').map(str::to_owned));
                }
            }
        }
        trace!("result={consumed}");
        Ok(consumed)
    }

    /// Fit text to the row budget and update the selected row's hint state.
    /// Parameters: self - layout; text - plain row; budget - remaining width.
    /// Returns: formatted lines.
    fn wrap(&mut self, text: &str, budget: usize) -> PyResult<Vec<String>> {
        trace!("self=<layout> text=<private> budget={budget}");
        let f = &self.f;
        let result = if text.starts_with("▶⤷ ") {
            f.call_method1("_wrap_expanded_selected_row", (text, self.width))?
                .extract()?
        } else if text.starts_with("▶ ") {
            let (body, pending) = f
                .call_method1("resolve_collapsed_multiline_suffix", (text, budget))?
                .extract::<(String, bool)>()?;
            let short = f
                .call_method1("_truncate_row", (&body, budget))?
                .extract::<String>()?;
            self.expand = short != body
                || f.call_method1("collapsed_multiline_row_needs_expand", (&body,))?
                    .is_truthy()?
                || pending;
            vec![short]
        } else if text.starts_with("  ") {
            vec![f.call_method1("_truncate_row", (text, budget))?.extract()?]
        } else {
            let body = if !self.expand && text.contains("x-expand") {
                f.call_method1("_strip_expand_hint", (text,))?
                    .extract::<String>()?
            } else {
                text.to_owned()
            };
            f.call_method1("_wrap_plain_paragraph", (body, self.width))?
                .extract()?
        };
        trace!("result=<private>");
        Ok(result)
    }

    /// Separate an account label from a row and remove its replaced age.
    /// Parameters: self - layout; body - note following row markers.
    /// Returns: remaining body and clipped label.
    fn account(&self, mut body: String) -> PyResult<(String, String)> {
        trace!("self=<layout> body=<private>");
        let f = &self.f;
        let mut account = String::new();
        if let Some((head, tail)) = body
            .strip_suffix('\u{e091}')
            .and_then(|s| s.rsplit_once('\u{e090}'))
        {
            account = tail
                .chars()
                .take(self.width.saturating_sub(4).max(1))
                .collect();
            body = f
                .call_method1("split_age_suffix", (head,))?
                .get_item(0)?
                .extract()?;
        }
        trace!("result=<private>");
        Ok((body, account))
    }

    /// Reapply row decoration and reserve suffix columns.
    /// Parameters: self - layout; row - encoded paragraph.
    /// Returns: None.
    fn note(&mut self, row: &str) -> PyResult<()> {
        trace!("self=<layout> row=<private>");
        let f = self.f.clone();
        let (wash, body) = f
            .call_method1("_split_deadline_bg_marker", (row,))?
            .extract::<(String, String)>()?;
        let (project, label, body) = f
            .call_method1("_split_project_marker", (body,))?
            .extract::<super::Segment>()?;
        let (marker, body) = f
            .call_method1("_split_row_marker", (body,))?
            .extract::<(String, String)>()?;
        let (body, account) = self.account(body)?;
        let (body, time) = f
            .call_method1("split_history_timestamp_suffix", (body,))?
            .extract::<(String, String)>()?;
        let (body, age) = f
            .call_method1("split_age_suffix", (body,))?
            .extract::<(String, String)>()?;
        let history = !time.is_empty();
        let suffix = if history { time } else { age };
        let gap = f.getattr("AGE_COLUMN_GAP")?.extract::<usize>()?;
        let reserve = if !account.is_empty() {
            account.chars().count() + gap
        } else if !suffix.is_empty() {
            suffix
                .chars()
                .count()
                .max(f.getattr("AGE_FIELD_WIDTH")?.extract()?)
                + gap
        } else {
            0
        };
        let mut rows = self.wrap(&body, self.width.saturating_sub(reserve).max(1))?;
        let bg = if wash.is_empty() {
            String::new()
        } else {
            format!("{}{wash}", f.getattr("DEADLINE_BG_ROW_MARKER")?)
        };
        let prefix = format!("{bg}{marker}");
        for (i, line) in rows.iter_mut().enumerate() {
            let square = if i == 0 && !project.is_empty() {
                f.call_method1("project_row_prefix", (&project, &label))?
                    .to_string()
            } else {
                String::new()
            };
            *line = format!("{bg}{square}{marker}{line}");
        }
        if !suffix.is_empty() && !rows.is_empty() {
            self.ages
                .set_item(self.lines.len() + rows.len() - 1, (suffix, prefix, history))?;
        }
        if let Some(first) = rows.first_mut() {
            if !account.is_empty() {
                let width = f
                    .call_method1("row_display_width", (&*first,))?
                    .extract::<usize>()?;
                let pad = self
                    .width
                    .saturating_sub(width + account.chars().count())
                    .max(gap);
                first.push_str(&format!("{}\u{e092}{account}\u{e093}", " ".repeat(pad)));
            }
        }
        self.lines.extend(rows);
        trace!("result=()");
        Ok(())
    }

    /// Route one paragraph or contiguous footer group.
    /// Parameters: self - layout; rows - remaining paragraphs.
    /// Returns: consumed paragraph count.
    fn consume(&mut self, rows: &[&str]) -> PyResult<usize> {
        trace!("self=<layout> rows=<private>");
        let row = rows[0];
        let mut consumed = 1;
        if self.f.getattr("FULL_WIDTH_RULE_MARKER")?.eq(row)? {
            self.lines.push(
                self.f
                    .getattr("_FULL_WIDTH_RULE_GLYPH")?
                    .to_string()
                    .repeat(self.width),
            );
        } else if self.f.getattr("WORKSPACE_TOP_RULE_MARKER")?.eq(row)? {
            self.lines.push(format!(
                "{row}{}",
                self.f
                    .call_method1("_workspace_top_rule_text", (self.width,))?
            ));
        } else if !self.activity(row, rows.get(1).copied().unwrap_or(""))? && !self.panel(row)? {
            let (header, footer) = self.footer_kind(row)?;
            if footer {
                consumed = self.footer(rows, header)?;
            } else {
                self.note(row)?;
            }
        }
        trace!("result={consumed}");
        Ok(consumed)
    }
}

/// Format browse overlay rows using the current measured width.
/// Parameters: f - display facade; raw - encoded payload; width - row budget; measure - optional pixel measurement.
/// Returns: plain overlay text with marker runs.
#[pyfunction]
fn format_notes_overlay_text(
    f: &Obj,
    raw: Option<&str>,
    width: isize,
    measure: &Obj,
) -> PyResult<Option<String>> {
    trace!("f=<display> raw=<private> width={width} measure=<callback>");
    let result = if let Some(text) = raw.filter(|s| !s.is_empty() && width > 0) {
        let mut layout = Layout {
            f: f.clone(),
            width: width as usize,
            lines: vec![],
            ages: PyDict::new(f.py()),
            expand: false,
            graph: None,
        };
        let paragraphs = text.split('\n').collect::<Vec<_>>();
        let mut index = 0;
        while index < paragraphs.len() {
            index += layout.consume(&paragraphs[index..])?;
        }
        Some(
            f.call_method1(
                "_apply_age_column",
                (layout.lines, layout.ages, width, measure),
            )?
            .extract::<Vec<String>>()?
            .join("\n"),
        )
    } else {
        raw.map(str::to_owned)
    };
    trace!("result=<private>");
    Ok(result)
}

/// Expose display operations to the Python facade.
/// Parameters: module - review extension.
/// Returns: None.
pub fn register(module: &Bound<PyModule>) -> PyResult<()> {
    trace!("module=keyboard_review");
    module.add_function(wrap_pyfunction!(format_notes_overlay_text, module)?)?;
    trace!("result=()");
    Ok(())
}
