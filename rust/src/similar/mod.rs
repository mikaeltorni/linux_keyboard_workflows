//! Fuzzy note comparison: ranking against one text and grouping duplicates.

pub mod score;
mod sequence;
pub mod words;

use crate::trace;
use score::Corpus;
use serde::Deserialize;

/// Position of a text in the request and its similarity.
pub type Match = (usize, f64);

/// A scan the service asks for.
#[derive(Deserialize)]
pub struct Request {
    minimum: f64,
    /// The text to compare, then its candidates.
    texts: Vec<String>,
}

/// Compare the first text of a request with the others.
///
/// Parameters: request - texts and the lowest score to keep.
/// Returns: matches numbered from the first candidate.
pub fn answer(request: &Request) -> Vec<Match> {
    trace!("similar::answer: texts={}", request.texts.len());
    let texts: Vec<_> = request.texts.iter().map(|text| words::prepare(text)).collect();
    let result = rank(&Corpus::new(&texts), request.minimum);
    trace!("similar::answer: matches={}", result.len());
    result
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
