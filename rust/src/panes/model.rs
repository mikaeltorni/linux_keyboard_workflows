//! The model an agent terminal shows in its status line.

use super::text::{lines, strip};
use crate::{pattern, trace};
use serde::Serialize;

/// Claude labels, the id that restores each one, and its short name in notes.
const CLAUDE: [(&str, &str, &str); 8] = [
    ("opus 5", "opus[1m]", "opus"),
    // Open terminals may still show the previous label.
    ("opus 4.8", "opus[1m]", "opus"),
    ("fable 5", "fable[1m]", "fable"),
    ("mythos 5", "claude-mythos-5", "mythos-5"),
    ("mythos 5 preview", "claude-mythos-preview", "mythos-preview"),
    ("sonnet 5", "sonnet-5[1m]", "sonnet-5"),
    ("sonnet 4.6", "sonnet-4-6[1m]", "sonnet-4.6"),
    ("haiku 4.5", "claude-haiku-4-5-20251001", "haiku-4.5"),
];

/// A model seen in a terminal.
#[derive(Debug, PartialEq, Serialize)]
pub struct Observed {
    /// Agent program.
    pub kind: String,
    /// Id that starts the same model again.
    pub launch_model: String,
    /// Short id used by the notes menu.
    pub note_model: String,
}

/// Read the newest model status.
///
/// Parameters: kind - agent program; capture - pane text.
/// Returns: the model, or nothing when none is shown or the kind is unknown.
pub fn observe(kind: &str, capture: &str) -> Option<Observed> {
    trace!("model::observe: kind={kind} bytes={}", capture.len());
    let kind = strip(kind).to_lowercase();
    let known = ["codex", "claude", "cline", "qwen", "api", "grok", "openrouter", "nvidia", "opencode"];
    let result = known
        .contains(&kind.as_str())
        .then(|| lines(capture).into_iter().rev().find_map(|line| models(&kind, line)))
        .flatten()
        .map(|(launch_model, note_model)| Observed { kind, launch_model, note_model });
    trace!("model::observe: result={result:?}");
    result
}

/// Read a model from one line.
///
/// Parameters: kind - lowercase agent program; line - pane line.
/// Returns: launch id and note id, or nothing.
fn models(kind: &str, line: &str) -> Option<(String, String)> {
    let same = |model: String| (model.clone(), model);
    let shown = match kind {
        "claude" => {
            let found = pattern!(concat!(
                r"(?i)^\s*(?:Claude\s+)?(Opus\s+5|Opus\s+4\.8|Fable\s+5|Mythos\s+5(?:\s+Preview)?|",
                r"Sonnet\s+5|Sonnet\s+4\.6|Haiku\s+4\.5)(?:\s+\([^\n)]*\))?\s+·",
            ))
            .captures(line)?;
            let label = found[1].to_lowercase().split_whitespace().collect::<Vec<_>>().join(" ");
            return CLAUDE.iter().find(|row| row.0 == label).map(|row| (row.1.into(), row.2.into()));
        }
        "opencode" => pattern!(r"(?i)^\s*[^·]+·\s*(.+?)\s+OpenCode\s+Go\s+·").captures(line).and_then(|found| {
            let label = found[1].split_whitespace().collect::<Vec<_>>().join(" ");
            let name = pattern!(r"(?i)\s+OpenCode\s+Go\s*$").replace(&label, "").to_lowercase();
            let slug = pattern!(r"[^a-z0-9._-]+").replace_all(&name, "-");
            let slug = slug.trim_matches('-');
            (!slug.is_empty()).then(|| same(format!("opencode-go/{slug}")))
        }),
        _ => None,
    };
    shown.or_else(|| {
        pattern!(concat!(
            r"(?i)^\s*([A-Za-z0-9][A-Za-z0-9._:/@+-]*)(?:\s+\([^\n)]*\))?\s+",
            r"(?:(?:low|medium|high|xhigh|max|ultra)\s+)?·",
        ))
        .captures(line)
        .or_else(|| {
            pattern!(r"(?i)^\s*(?:model|using)\s*[:=]\s*([A-Za-z0-9][A-Za-z0-9._:/@+-]*)\b").captures(line)
        })
        .map(|found| same(found[1].to_owned()))
    })
}
