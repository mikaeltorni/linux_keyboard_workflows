//! Fuzzy note comparison: ranking against one text and grouping duplicates.

pub mod score;
mod sequence;
pub mod words;

use crate::trace;
use score::Corpus;
use serde::Deserialize;
use std::io;

/// Position of a text in the request and its similarity.
pub type Match = (usize, f64);

/// A scan the service asks for.
#[derive(Deserialize)]
struct Request {
    minimum: f64,
    /// Each text is `[normalized, sorted words]`.
    texts: Vec<(String, String)>,
}

/// Answer the scan requested on stdin.
///
/// Parameters: none, reads JSON from stdin and writes JSON to stdout.
/// Returns: unit, or an error for a malformed request.
pub fn run() -> serde_json::Result<()> {
    trace!("similar::run: parameters=none");
    let request: Request = serde_json::from_reader(io::stdin().lock())?;
    let corpus = Corpus::new(&request.texts);
    let reply = serde_json::to_string(&rank(&corpus, request.minimum))?;
    println!("{reply}");
    trace!("similar::run: result=()");
    Ok(())
}

/// Score every text after the first against the first.
///
/// Parameters: corpus - prepared texts; minimum - lowest score to keep.
/// Returns: matches in request order, numbered from the first candidate.
pub fn rank(corpus: &Corpus, minimum: f64) -> Vec<Match> {
    trace!("rank: texts={} minimum={minimum}", corpus.len());
    let matches: Vec<Match> = (1..corpus.len())
        .map(|index| (index - 1, corpus.similarity(0, index, minimum)))
        .filter(|(_, score)| *score >= minimum)
        .collect();
    trace!("rank: matches={}", matches.len());
    matches
}

/// Group texts whose similarity reaches the minimum, following chains.
///
/// Parameters: corpus - prepared texts; minimum - lowest score that links two texts.
/// Returns: groups of two or more, largest first, scored against their first member.
pub fn cluster(corpus: &Corpus, minimum: f64) -> Vec<Vec<Match>> {
    trace!("cluster: texts={} minimum={minimum}", corpus.len());
    let count = corpus.len();
    let mut group: Vec<usize> = (0..count).collect();
    for left in 0..count {
        for right in left + 1..count {
            // Texts already in one group need no further comparison.
            if group[left] != group[right] && corpus.similarity(left, right, minimum) >= minimum {
                let (kept, merged) = (group[left].min(group[right]), group[left].max(group[right]));
                group.iter_mut().filter(|id| **id == merged).for_each(|id| *id = kept);
            }
        }
    }
    let mut members = vec![Vec::new(); count];
    for (index, id) in group.into_iter().enumerate() {
        let score = if id == index { 1.0 } else { corpus.similarity(id, index, 0.0) };
        members[id].push((index, score));
    }
    members.retain(|group| group.len() > 1);
    members.sort_by_key(|group| std::cmp::Reverse(group.len()));
    trace!("cluster: groups={}", members.len());
    members
}
