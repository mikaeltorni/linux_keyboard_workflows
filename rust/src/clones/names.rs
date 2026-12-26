//! Suggests what to call the project of a cloned repository.
use crate::trace;
use serde::Serialize;

/// Suggested name and short label of a project.
#[derive(Serialize, Debug, PartialEq)]
pub struct Names {
    name: String,
    label: String,
}

/// Suggest a name and a label.
///
/// Parameters: repository - name of the repository.
/// Returns: `Linux Agent` and `LA` for `linux_agent`; the first three letters label a single word.
pub fn suggest(repository: &str) -> Names {
    trace!("names::suggest: repository={repository}");
    let parted = |letter: char| matches!(letter, '_' | '-' | '.') || letter.is_whitespace();
    let words: Vec<&str> = repository.split(parted).filter(|word| !word.is_empty()).collect();
    let capital = |word: &&str| {
        let mut letters = word.chars();
        letters.next().into_iter().flat_map(char::to_uppercase).chain(letters).collect::<String>()
    };
    let letters: String = if words.len() > 1 {
        words.iter().filter_map(|word| word.chars().next()).filter(|letter| letter.is_alphanumeric()).take(4).collect()
    } else {
        repository.chars().filter(|letter| letter.is_alphanumeric()).take(3).collect()
    };
    let result = Names {
        name: words.iter().map(capital).collect::<Vec<_>>().join(" "),
        label: letters.to_uppercase(),
    };
    trace!("names::suggest: result={result:?}");
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Use initials for several words and the first letters for one.
    ///
    /// Parameters: none.
    /// Returns: nothing.
    #[test]
    fn suggests_names() {
        trace!("suggests_names: parameters=none");
        for (repository, name, label) in [
            ("phrase_automation", "Phrase Automation", "PA"),
            ("a-b.c d_e", "A B C D E", "ABCD"),
            (" cerebra ", "Cerebra", "CER"),
            ("", "", ""),
        ] {
            assert_eq!(suggest(repository), Names { name: name.into(), label: label.into() });
        }
        trace!("suggests_names: result=()");
    }
}
