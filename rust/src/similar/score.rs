//! Similarity score of two notes, from their characters and words.

use super::sequence::{Alphabet, Sequence};
use crate::trace;
use std::collections::{BTreeSet, HashMap};

/// One note prepared for repeated comparison.
struct Text {
    normalized: Sequence,
    sorted_words: Sequence,
    /// Distinct word numbers.
    words: BTreeSet<usize>,
}

/// All texts of one request, sharing character and word numbers.
pub struct Corpus {
    texts: Vec<Text>,
}

impl Corpus {
    /// Prepare the texts of a request.
    ///
    /// Parameters: texts - normalized text and its sorted, space-joined words.
    /// Returns: the prepared texts in the same order.
    pub fn new(texts: &[(String, String)]) -> Self {
        trace!("Corpus::new: texts={}", texts.len());
        let mut alphabet = Alphabet::default();
        let mut numbers = HashMap::new();
        let texts = texts
            .iter()
            .map(|(normalized, sorted)| Text {
                normalized: alphabet.sequence(normalized),
                sorted_words: alphabet.sequence(sorted),
                words: sorted
                    .split_whitespace()
                    .map(|word| {
                        let next = numbers.len();
                        *numbers.entry(word).or_insert(next)
                    })
                    .collect(),
            })
            .collect();
        trace!("Corpus::new: words={}", numbers.len());
        Self { texts }
    }

    /// Count the prepared texts.
    ///
    /// Parameters: self - the corpus.
    /// Returns: the number of texts.
    pub(super) fn len(&self) -> usize {
        trace!("Corpus::len: self=corpus");
        let count = self.texts.len();
        trace!("Corpus::len: count={count}");
        count
    }

    /// Score two texts by the strongest of three signals: characters in
    /// order, characters with the words sorted, and shared vocabulary.
    ///
    /// Parameters: left, right - text positions; floor - scores below this need not be exact.
    /// Returns: a score from 0 to 1, exact when it reaches the floor.
    pub fn similarity(&self, left: usize, right: usize, floor: f64) -> f64 {
        trace!("similarity: left={left} right={right} floor={floor}");
        let (a, b) = (&self.texts[left], &self.texts[right]);
        let score = if a.normalized.is_empty() || b.normalized.is_empty() {
            0.0
        } else if a.normalized == b.normalized {
            1.0
        } else {
            let mut best = shared_words(&a.words, &b.words);
            for (a, b) in [(&a.sorted_words, &b.sorted_words), (&a.normalized, &b.normalized)] {
                // The full comparison is slow; skip it when it cannot matter.
                let limit = a.ratio_limit(b);
                if limit > best && limit >= floor {
                    best = best.max(a.ratio(b));
                }
            }
            best
        };
        trace!("similarity: score={score}");
        score
    }
}

/// Measure the vocabulary two texts share.
///
/// Parameters: a, b - distinct word numbers.
/// Returns: shared words divided by all words, 0 when either is empty.
fn shared_words(a: &BTreeSet<usize>, b: &BTreeSet<usize>) -> f64 {
    trace!("shared_words: a={} b={}", a.len(), b.len());
    let shared = a.intersection(b).count();
    let score = if shared == 0 { 0.0 } else { shared as f64 / (a.len() + b.len() - shared) as f64 };
    trace!("shared_words: score={score}");
    score
}
