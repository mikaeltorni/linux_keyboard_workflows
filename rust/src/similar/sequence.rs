//! Character matching with the same results as Python's `difflib.SequenceMatcher`.

use crate::trace;
use std::collections::HashMap;
use std::ops::Range;

/// Texts at least this long ignore very common characters as match starts.
const POPULAR_MIN_LENGTH: usize = 200;

/// Numbers characters in order of appearance, so tables can be plain arrays.
#[derive(Default)]
pub struct Alphabet {
    numbers: HashMap<char, usize>,
}

impl Alphabet {
    /// Convert text to character numbers.
    ///
    /// Parameters: self - known characters; text - text to convert.
    /// Returns: the converted text.
    pub fn sequence(&mut self, text: &str) -> Sequence {
        trace!("Alphabet::sequence: known={} bytes={}", self.numbers.len(), text.len());
        let mut counts = Vec::new();
        let items: Vec<usize> = text
            .chars()
            .map(|character| {
                let next = self.numbers.len();
                let number = *self.numbers.entry(character).or_insert(next);
                if counts.len() <= number {
                    counts.resize(number + 1, 0);
                }
                counts[number] += 1;
                number
            })
            .collect();
        trace!("Alphabet::sequence: length={}", items.len());
        Sequence { items, counts }
    }
}

/// Text as character numbers, with how often each number occurs.
#[derive(PartialEq)]
pub struct Sequence {
    items: Vec<usize>,
    counts: Vec<usize>,
}

impl Sequence {
    /// Report whether the text is blank.
    ///
    /// Parameters: self - the text.
    /// Returns: true when it has no characters.
    pub fn is_empty(&self) -> bool {
        trace!("Sequence::is_empty: length={}", self.items.len());
        let empty = self.items.is_empty();
        trace!("Sequence::is_empty: empty={empty}");
        empty
    }

    /// Bound the ratio cheaply by ignoring character order.
    ///
    /// Parameters: self, other - texts to compare.
    /// Returns: a value the real ratio never exceeds.
    pub fn ratio_limit(&self, other: &Self) -> f64 {
        trace!("ratio_limit: a={} b={}", self.items.len(), other.items.len());
        let shared = self.counts.iter().zip(&other.counts).map(|(a, b)| a.min(b)).sum();
        let limit = self.ratio_of(other, shared);
        trace!("ratio_limit: limit={limit}");
        limit
    }

    /// Compare two texts; the order of the operands can change the result.
    ///
    /// Parameters: self, other - texts to compare.
    /// Returns: the share of characters in matching blocks, from 0 to 1.
    pub fn ratio(&self, other: &Self) -> f64 {
        trace!("ratio: a={} b={}", self.items.len(), other.items.len());
        let ratio = self.ratio_of(other, Matcher::new(&self.items, other).matched());
        trace!("ratio: ratio={ratio}");
        ratio
    }

    /// Turn a matched character count into a ratio.
    ///
    /// Parameters: self, other - compared texts; matched - characters in common.
    /// Returns: twice the matches over the combined length, 0 when either is blank.
    fn ratio_of(&self, other: &Self, matched: usize) -> f64 {
        trace!("ratio_of: matched={matched}");
        let ratio = if self.is_empty() || other.is_empty() {
            0.0
        } else {
            2.0 * matched as f64 / (self.items.len() + other.items.len()) as f64
        };
        trace!("ratio_of: ratio={ratio}");
        ratio
    }
}

/// Finds matching blocks between two texts.
struct Matcher<'a> {
    a: &'a [usize],
    b: &'a [usize],
    /// Ascending positions in `b` of each character that may start a match.
    positions: Vec<Vec<usize>>,
    /// Match lengths ending at each `b` position, offset by one; zero between rows.
    previous: Vec<usize>,
    current: Vec<usize>,
}

impl<'a> Matcher<'a> {
    /// Index the second text.
    ///
    /// Parameters: a - characters to look up; b - text to index.
    /// Returns: a matcher ready to run.
    fn new(a: &'a [usize], b: &'a Sequence) -> Self {
        trace!("Matcher::new: a={} b={}", a.len(), b.items.len());
        let length = b.items.len();
        let mut positions = vec![Vec::new(); b.counts.len()];
        for (index, &item) in b.items.iter().enumerate() {
            if length < POPULAR_MIN_LENGTH || b.counts[item] <= length / 100 + 1 {
                positions[item].push(index);
            }
        }
        trace!("Matcher::new: characters={}", positions.len());
        Self { a, b: &b.items, positions, previous: vec![0; length + 1], current: vec![0; length + 1] }
    }

    /// Count characters in matching blocks: the longest block, then the
    /// longest on each side of it, and so on.
    ///
    /// Parameters: self - the matcher.
    /// Returns: the total matched characters.
    fn matched(&mut self) -> usize {
        trace!("matched: self=matcher");
        let mut total = 0;
        let mut pending = vec![(0..self.a.len(), 0..self.b.len())];
        while let Some((a, b)) = pending.pop() {
            if a.is_empty() || b.is_empty() {
                continue;
            }
            let (start_a, start_b, size) = self.longest(a.clone(), b.clone());
            if size > 0 {
                total += size;
                pending.push((a.start..start_a, b.start..start_b));
                pending.push((start_a + size..a.end, start_b + size..b.end));
            }
        }
        trace!("matched: total={total}");
        total
    }

    /// Find the longest matching block, preferring the earliest.
    ///
    /// Parameters: self - the matcher; in_a, in_b - ranges to search.
    /// Returns: block start in a, start in b, and size.
    fn longest(&mut self, in_a: Range<usize>, in_b: Range<usize>) -> (usize, usize, usize) {
        trace!("longest: in_a={in_a:?} in_b={in_b:?}");
        let (mut start_a, mut start_b, mut size) = (in_a.start, in_b.start, 0);
        let mut filled: &[usize] = &[];
        for i in in_a.clone() {
            let row = self.positions.get(self.a[i]).map_or(&[][..], |all| {
                let from = all.partition_point(|&j| j < in_b.start);
                let to = all.partition_point(|&j| j < in_b.end);
                &all[from..to]
            });
            for &j in row {
                let length = self.previous[j] + 1;
                self.current[j + 1] = length;
                if length > size {
                    (start_a, start_b, size) = (i + 1 - length, j + 1 - length, length);
                }
            }
            filled.iter().for_each(|&j| self.previous[j + 1] = 0);
            std::mem::swap(&mut self.previous, &mut self.current);
            filled = row;
        }
        filled.iter().for_each(|&j| self.previous[j + 1] = 0);
        // Common characters cannot start a block but may extend one.
        while start_a > in_a.start && start_b > in_b.start && self.a[start_a - 1] == self.b[start_b - 1] {
            (start_a, start_b, size) = (start_a - 1, start_b - 1, size + 1);
        }
        while start_a + size < in_a.end && start_b + size < in_b.end && self.a[start_a + size] == self.b[start_b + size] {
            size += 1;
        }
        trace!("longest: start_a={start_a} start_b={start_b} size={size}");
        (start_a, start_b, size)
    }
}
