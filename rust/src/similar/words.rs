//! Comparison form of note text, with the same Unicode rules as the Python application.

use crate::notes::text::is_space;
use crate::trace;
use unicode_normalization::{char::canonical_combining_class, UnicodeNormalization};
use unicode_properties::{GeneralCategoryGroup, UnicodeGeneralCategory};

/// Reduce text to a form where case, accents and spacing do not matter.
///
/// Parameters: text - raw note text.
/// Returns: the folded text on one line, possibly empty.
pub fn normalize(text: &str) -> String {
    trace!("words::normalize: text=<private> bytes={}", text.len());
    let plain: String = text
        .nfkd()
        .filter(|character| !is_accent(*character))
        .collect();
    let folded = caseless::default_case_fold_str(&plain);
    let words: Vec<&str> = folded.split(is_space).filter(|word| !word.is_empty()).collect();
    let result = words.join(" ");
    trace!("words::normalize: result=<private> bytes={}", result.len());
    result
}

/// Report whether a character combines with the one before it.
///
/// Parameters: character - the character to classify.
/// Returns: whether its canonical combining class is not zero.
fn is_accent(character: char) -> bool {
    trace!("words::is_accent: character={character:?}");
    let result = canonical_combining_class(character) != 0;
    trace!("words::is_accent: result={result}");
    result
}

/// List the words of normalized text in order.
///
/// Parameters: normalized - text from `normalize`.
/// Returns: its runs of letters, numbers and underscores.
pub fn tokens(normalized: &str) -> Vec<&str> {
    trace!("words::tokens: normalized=<private> bytes={}", normalized.len());
    let result: Vec<&str> = normalized
        .split(|character| !is_word(character))
        .filter(|word| !word.is_empty())
        .collect();
    trace!("words::tokens: count={}", result.len());
    result
}

/// Report whether a character can be part of a word.
///
/// Parameters: character - the character to classify.
/// Returns: whether it is a letter, a number or an underscore.
fn is_word(character: char) -> bool {
    trace!("words::is_word: character={character:?}");
    let result = character == '_'
        || matches!(
            character.general_category_group(),
            GeneralCategoryGroup::Letter | GeneralCategoryGroup::Number
        );
    trace!("words::is_word: result={result}");
    result
}

/// Prepare raw text for `Corpus`.
///
/// Parameters: text - raw note text.
/// Returns: the normalized text and its words in sorted order.
pub fn prepare(text: &str) -> (String, String) {
    trace!("words::prepare: text=<private> bytes={}", text.len());
    let normalized = normalize(text);
    let mut words = tokens(&normalized);
    words.sort_unstable();
    let sorted = words.join(" ");
    trace!("words::prepare: result=<private>");
    (normalized, sorted)
}
