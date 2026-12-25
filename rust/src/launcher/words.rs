//! Shell-style word splitting of a typed command.

use crate::trace;

/// Split text into words, honoring quotes and backslashes.
///
/// Parameters: text - command text; `#` and shell operators are ordinary text.
/// Returns: the words, or None when a quote or escape is unfinished.
pub fn split(text: &str) -> Option<Vec<String>> {
    trace!("split: text={text:?}");
    let mut words = Vec::new();
    let mut word: Option<String> = None;
    let mut characters = text.chars();
    while let Some(character) = characters.next() {
        match character {
            ' ' | '\t' | '\r' | '\n' => words.extend(word.take()),
            '\\' => word.get_or_insert_default().push(characters.next()?),
            '\'' => {
                let word = word.get_or_insert_default();
                loop {
                    match characters.next()? {
                        '\'' => break,
                        inner => word.push(inner),
                    }
                }
            }
            '"' => {
                let word = word.get_or_insert_default();
                loop {
                    match characters.next()? {
                        '"' => break,
                        '\\' => {
                            let escaped = characters.next()?;
                            if !matches!(escaped, '"' | '\\') {
                                word.push('\\');
                            }
                            word.push(escaped);
                        }
                        inner => word.push(inner),
                    }
                }
            }
            other => word.get_or_insert_default().push(other),
        }
    }
    words.extend(word);
    trace!("split: words={words:?}");
    Some(words)
}

/// Find the last path component of an executable.
///
/// Parameters: executable - name or path.
/// Returns: the text after the last slash.
pub fn base_name(executable: &str) -> &str {
    let name = executable.rsplit('/').next().unwrap_or_default();
    trace!("base_name: executable={executable}, name={name}");
    name
}

#[cfg(test)]
mod tests {
    use super::split;

    /// Split quoted, escaped and unfinished text.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn splits_like_a_shell() {
        println!("parameters=none");
        for (text, expected) in [
            ("  a  b ", Some(vec!["a", "b"])),
            (
                "cca -m 'fix the bug' # x",
                Some(vec!["cca", "-m", "fix the bug", "#", "x"]),
            ),
            (r#""a\"b\c" d\ e ''"#, Some(vec![r#"a"b\c"#, "d e", ""])),
            ("a 'b", None),
            ("a \"b", None),
            ("a\\", None),
        ] {
            let actual = split(text);
            let expected = expected.map(|words| words.into_iter().map(String::from).collect());
            assert_eq!(actual, expected, "{text}");
        }
        println!("None");
    }
}
