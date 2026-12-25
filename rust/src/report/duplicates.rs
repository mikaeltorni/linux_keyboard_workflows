//! Groups of open notes with nearly the same text.

use super::rounded;
use crate::notes::{store::Document, ACTIVE_COLLECTIONS};
use crate::similar::{self, score::Corpus, words};
use crate::trace;
use serde::Serialize;

/// All groups found at one similarity.
#[derive(Serialize)]
pub struct Report {
    threshold: f64,
    clusters: Vec<Cluster>,
}

/// Notes that repeat each other.
#[derive(Serialize)]
struct Cluster {
    size: usize,
    notes: Vec<Member>,
}

/// One note of a group.
#[derive(Clone, Serialize)]
struct Member {
    id: String,
    text: String,
    collection: &'static str,
    /// Similarity to the group's first note.
    score: f64,
}

/// Group similar notes, largest group first.
///
/// Parameters: document - notes to compare; threshold - similarity that links two notes.
/// Returns: every group of two or more.
pub fn find(document: &Document, threshold: f64) -> Report {
    trace!("duplicates::find: document=<private> threshold={threshold}");
    let mut members = Vec::new();
    for collection in ACTIVE_COLLECTIONS {
        for note in document.notes(collection) {
            let field = |name: &str| note[name].as_str().unwrap_or_default().to_owned();
            members.push(Member { id: field("id"), text: field("text"), collection, score: 0.0 });
        }
    }
    let texts: Vec<_> = members.iter().map(|member| words::prepare(&member.text)).collect();
    let clusters: Vec<Cluster> = similar::cluster(&Corpus::new(&texts), threshold)
        .into_iter()
        .map(|group| Cluster {
            size: group.len(),
            notes: group
                .into_iter()
                .map(|(index, score)| Member { score: rounded(score), ..members[index].clone() })
                .collect(),
        })
        .collect();
    trace!("duplicates::find: clusters={}", clusters.len());
    Report { threshold, clusters }
}

/// Write the groups for people.
///
/// Parameters: report - groups from `find`.
/// Returns: several lines, or one saying that nothing was found.
pub fn describe(report: &Report) -> String {
    trace!("duplicates::describe: clusters={}", report.clusters.len());
    let (count, threshold) = (report.clusters.len(), report.threshold);
    let result = if count == 0 {
        format!("No near-duplicate notes found (threshold {threshold:.2}).")
    } else {
        let mut lines = vec![format!(
            "Found {count} near-duplicate group(s) (threshold {threshold:.2}):"
        )];
        for (index, cluster) in report.clusters.iter().enumerate() {
            lines.push(format!("\nGroup {} ({} notes):", index + 1, cluster.size));
            for note in &cluster.notes {
                let mark = match note.score >= 1.0 {
                    true => "•".to_owned(),
                    false => format!("~{:.2}", note.score),
                };
                lines.push(format!("  [{mark}] ({}) {}", note.collection, note.text));
            }
        }
        lines.join("\n")
    };
    trace!("duplicates::describe: result=<private>");
    result
}
