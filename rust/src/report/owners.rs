//! Agent task summaries that are saved on more than one note.

use super::rounded;
use crate::notes::{entry, store::Document, text::strip, title};
use crate::similar::words;
use crate::trace;
use serde::Serialize;
use serde_json::{Map, Value};
use std::collections::{BTreeMap, HashSet};

/// Words found in many titles, which say nothing about one note.
const COMMON_WORDS: [&str; 20] = [
    "and", "are", "but", "chore", "docs", "feat", "fix", "for", "from", "its", "not", "perf",
    "refactor", "test", "that", "the", "then", "this", "with", "wt",
];
/// Shorter words match by accident too often.
const SHORTEST_WORD: usize = 3;

/// Every summary that needs a single owner.
#[derive(Serialize)]
pub struct Report {
    pub fixed: bool,
    pub conflicts: Vec<Conflict>,
}

/// One summary and the notes that carry it.
#[derive(Serialize)]
pub struct Conflict {
    title: String,
    owner_id: String,
    duplicate_ids: Vec<String>,
    /// Share of the title's words found in each note.
    scores: Map<String, Value>,
    /// The same shares, unrounded, with the owner first.
    #[serde(skip)]
    evidence: Vec<f64>,
}

/// A note that carries a summary, ordered by how likely it is the owner.
#[derive(Debug)]
struct Holder {
    score: f64,
    created_at: String,
    id: String,
}

/// Find summaries on several in-progress notes, ordered by title.
///
/// The owner shares the most words with the title; the newest note wins a tie.
///
/// Parameters: document - notes to check.
/// Returns: each shared summary with its likely owner.
pub fn find(document: &Document) -> Report {
    trace!("owners::find: document=<private>");
    let mut by_title: BTreeMap<&str, Vec<Holder>> = BTreeMap::new();
    for note in document.notes("in_progress_notes") {
        let field = |name: &str| note[name].as_str().unwrap_or_default();
        let title = strip(field("agent_task"));
        if title::is_agent(title) {
            by_title.entry(title).or_default().push(Holder {
                score: evidence(title, field("text")),
                created_at: field("created_at").to_owned(),
                id: field("id").to_owned(),
            });
        }
    }
    let shared = by_title.into_iter().filter(|(_, holders)| holders.len() > 1);
    let conflicts: Vec<Conflict> = shared.map(|(title, holders)| rank(title, holders)).collect();
    trace!("owners::find: conflicts={}", conflicts.len());
    Report { fixed: false, conflicts }
}

/// Clear every shared summary from the notes that do not own it.
///
/// Parameters: document - notes to change.
/// Returns: the summaries that were shared.
pub fn repair(document: &mut Document) -> Report {
    trace!("owners::repair: document=<private>");
    let result = find(document);
    let notes = document.fields.get_mut("in_progress_notes").and_then(Value::as_array_mut);
    for note in notes.into_iter().flatten().filter_map(Value::as_object_mut) {
        let field = |name: &str| note.get(name).and_then(Value::as_str).unwrap_or_default();
        let (id, task) = (field("id"), strip(field("agent_task")));
        let shared = |conflict: &Conflict| {
            conflict.title == task && conflict.duplicate_ids.iter().any(|other| other == id)
        };
        if result.conflicts.iter().any(shared) {
            entry::clear_task(note);
        }
    }
    trace!("owners::repair: conflicts={}", result.conflicts.len());
    result
}

/// Choose the owner of one summary.
///
/// Parameters: title - the summary; holders - notes that carry it.
/// Returns: the conflict with its most likely owner first.
fn rank(title: &str, mut holders: Vec<Holder>) -> Conflict {
    trace!("owners::rank: title={title:?} holders={holders:?}");
    holders.sort_by(|left, right| {
        let score = right.score.total_cmp(&left.score);
        score.then_with(|| (&right.created_at, &right.id).cmp(&(&left.created_at, &left.id)))
    });
    let scores =
        holders.iter().map(|holder| (holder.id.clone(), rounded(holder.score).into())).collect();
    let evidence = holders.iter().map(|holder| holder.score).collect();
    let mut ids = holders.into_iter().map(|holder| holder.id);
    let owner_id = ids.next().unwrap_or_default();
    trace!("owners::rank: owner_id={owner_id}");
    Conflict { title: title.into(), owner_id, duplicate_ids: ids.collect(), scores, evidence }
}

/// Measure how much of a title appears in a note.
///
/// Parameters: title - the summary; text - the note's own text.
/// Returns: share of the title's distinctive words found in the text.
fn evidence(title: &str, text: &str) -> f64 {
    trace!("owners::evidence: title={title:?} text=<private>");
    let title = match title::split(title) {
        Some(parts) => format!("{} {}", parts.summary, separated(&parts.worktree)),
        None => {
            let fields: Vec<&str> = title.rsplitn(3, " - ").collect();
            match fields[..] {
                [worktree, _, summary] => format!("{summary} {}", separated(worktree)),
                _ => fields.last().copied().unwrap_or_default().to_owned(),
            }
        }
    };
    let (title, text) = (words::normalize(&title), words::normalize(text));
    let expected: HashSet<&str> = words::tokens(&title)
        .into_iter()
        .filter(|word| word.chars().count() >= SHORTEST_WORD && !COMMON_WORDS.contains(word))
        .collect();
    let present: HashSet<&str> = words::tokens(&text).into_iter().collect();
    let found = expected.intersection(&present).count();
    let result = if expected.is_empty() { 0.0 } else { found as f64 / expected.len() as f64 };
    trace!("owners::evidence: result={result}");
    result
}

/// Split a worktree name into words.
///
/// Parameters: name - worktree folder name.
/// Returns: the name with spaces for dashes and underscores.
fn separated(name: &str) -> String {
    trace!("owners::separated: name={name}");
    let result = name.replace(['-', '_'], " ");
    trace!("owners::separated: result={result}");
    result
}

/// Write the shared summaries for people.
///
/// Parameters: report - conflicts from `find`.
/// Returns: several lines, or one saying that nothing is wrong.
pub fn describe(report: &Report) -> String {
    trace!("owners::describe: conflicts={}", report.conflicts.len());
    let result = if report.conflicts.is_empty() {
        "No AI task summary is shared by two notes.".to_owned()
    } else {
        let count = report.conflicts.len();
        let mut lines = vec![format!("{count} AI task summary(s) shared by several notes:")];
        for conflict in &report.conflicts {
            lines.push(format!("\n  {}", conflict.title));
            let duplicate = if report.fixed { "cleared from" } else { "also on" };
            let ids = std::iter::once(&conflict.owner_id).chain(&conflict.duplicate_ids);
            for (index, (id, score)) in ids.zip(&conflict.evidence).enumerate() {
                let role = if index == 0 { "owner " } else { duplicate };
                lines.push(format!("    {role} {id}  (evidence {score:.2})"));
            }
        }
        lines.join("\n")
    };
    trace!("owners::describe: result=<private>");
    result
}
