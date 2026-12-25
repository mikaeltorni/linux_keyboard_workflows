//! Terminal colours: the only sign that text in an empty input box is a hint.

use super::text::{lines, strip, strip_end};
use super::text_box::prompt;
use crate::{pattern, trace};
use regex::Regex;

/// Find colour and cursor sequences.
///
/// Parameters: none.
/// Returns: the compiled pattern.
fn sequences() -> &'static Regex {
    pattern!(r"\x1b\[([0-9;:?]*)([@-~])")
}

/// Recognize the styling of placeholder text.
///
/// Parameters: parameters - what stands between `ESC [` and `m`.
/// Returns: whether it selects faint text or the dark half of the grey ramp.
fn is_dim(parameters: &str) -> bool {
    let fields: Vec<&str> = parameters.split([';', ':']).filter(|field| !field.is_empty()).collect();
    fields == ["2"]
        || fields
            .windows(3)
            .find(|part| part[0] == "38" && part[1] == "5")
            .and_then(|part| part[2].parse::<u32>().ok())
            .is_some_and(|colour| (232..=243).contains(&colour))
}

/// Add a run of text, blanked when it is a dim hint.
///
/// Box borders and prompt glyphs are dim too, but they must survive.
///
/// Parameters: out - text so far; run - text to add; dim - whether it is dim.
/// Returns: nothing.
fn push_run(out: &mut String, run: &str, dim: bool) {
    let chrome = |letter: char| "│┃╭╮╯╰┌┐┘└─━═┆┄┈ \t›❯>".contains(letter);
    if dim && !run.chars().all(chrome) {
        out.extend(run.chars().map(|_| ' '));
    } else {
        out.push_str(run);
    }
}

/// Remove styling, and dim hints with it on the prompt line.
///
/// Parameters: line - one styled line that holds a prompt.
/// Returns: the plain line.
fn without_hint(line: &str) -> String {
    trace!("styling::without_hint: bytes={}", line.len());
    let (mut out, mut dim, mut position) = (String::new(), false, 0);
    for found in sequences().captures_iter(line) {
        let whole = found.get(0).expect("a match has a whole");
        push_run(&mut out, &line[position..whole.start()], dim);
        position = whole.end();
        if &found[2] == "m" {
            dim = is_dim(&found[1]);
        }
    }
    push_run(&mut out, &line[position..], dim);
    trace!("styling::without_hint: result={}", out.len());
    out
}

/// Turn a styled capture into plain text without input hints.
///
/// Parameters: styled - output of `tmux capture-pane -e`.
/// Returns: plain text, each line without trailing space.
pub fn plain(styled: &str) -> String {
    trace!("styling::plain: bytes={}", styled.len());
    let mut result = String::with_capacity(styled.len());
    for (index, line) in lines(styled).into_iter().enumerate() {
        if index > 0 {
            result.push('\n');
        }
        let mut plain = sequences().replace_all(line, "");
        if prompt(strip(&plain)).is_some() {
            plain = without_hint(line).into();
        }
        result.push_str(strip_end(&plain));
    }
    if styled.ends_with('\n') && !result.is_empty() {
        result.push('\n');
    }
    trace!("styling::plain: result={}", result.len());
    result
}
