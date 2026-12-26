//! Turns note rows with private markers into plain text and Pango markup.
//!
//! Marked runs first become placeholders, so later steps cannot split them.

use crate::trace;
use serde::Deserialize;

const LABEL: char = '\u{e00f}';
const DEADLINE: char = '\u{e010}';
const PAD: char = '\u{e025}';
const WEEK_FILL: char = '\u{e03c}';
const CELL: char = '\u{e02c}';
const RUNTIME: char = '\u{e095}';
const BADGE: char = '\u{e009}';
const CODE: char = '\u{e040}';
const COUNTER: char = '\u{e03d}';
const DONE: char = '\u{e004}';
const PIN: &str = "\u{1f4cc}";
const STAR_COLOR: &str = "#f6cf53";
/// Characters of a calendar square, and of the token count that ends it.
const CELL_WIDTH: usize = 13;
const TOKEN_WIDTH: usize = 5;
/// Where the star count of a square starts and ends.
const STAR: (usize, usize) = (1, 4);
const PENDING: &str = "#b8bdc9";
const REVIEWED: &str = "#e0b8ff";
/// How far the wash of a selected deadline row moves towards white.
const LIGHTEN: f64 = 0.28;

/// Start, end and color of each run that is colored inside a row.
const RUNS: [(char, char, &str); 13] = [
    ('\u{e011}', '\u{e012}', "#ff4d4d"),
    ('\u{e018}', '\u{e019}', "#c49bff"),
    ('\u{e01a}', '\u{e01b}', "#ff9f43"),
    ('\u{e01c}', '\u{e01d}', "#b0b0b0"),
    ('\u{e01e}', '\u{e01f}', "#8fa3b8"),
    ('\u{e021}', '\u{e022}', "#7d828c"),
    ('\u{e024}', '\u{e025}', "#6bd968"),
    ('\u{e026}', '\u{e027}', "#ff6b6b"),
    ('\u{e02e}', '\u{e02f}', STAR_COLOR),
    ('\u{e030}', '\u{e031}', "#68d9d0"),
    ('\u{e034}', '\u{e035}', "#c6ced8"),
    ('\u{e036}', '\u{e037}', "#00ffe6"),
    ('\u{e038}', '\u{e039}', PENDING),
];
const REVIEWED_RUN: (char, char, &str) = ('\u{e03a}', '\u{e03b}', REVIEWED);

/// A request to render a whole overlay text.
#[derive(Debug, Deserialize)]
pub struct Text {
    text: String,
}

/// A placeholder with the text and markup that take its place.
struct Swap {
    key: String,
    plain: String,
    markup: String,
}

impl Text {
    /// Render every row.
    ///
    /// Parameters: self - overlay text with private markers.
    /// Returns: the visible text and its markup.
    pub fn render(&self) -> (String, String) {
        trace!("Text::render: text={} bytes", self.text.len());
        let text = self.text.replace("\n\u{e0f8}\n", "\n");
        let rows: Vec<(String, String)> = text.split('\n').map(row).collect();
        let (plain, markup): (Vec<_>, Vec<_>) = rows.into_iter().unzip();
        let result = (plain.join("\n"), markup.join("\n"));
        trace!("Text::render: result={} bytes", result.1.len());
        result
    }
}

/// Render one row.
///
/// Parameters: line - row with private markers.
/// Returns: the visible text and its markup.
fn row(line: &str) -> (String, String) {
    trace!("markup::row: line={} bytes", line.len());
    let line = line.strip_prefix('\u{e03e}').unwrap_or(line);
    let (mut line, account) = split_account(line);
    if let Some(visible) = code_row(&line) {
        let result = (visible.clone(), span("foreground=\"#b9e4f4\"", &escape(&visible)));
        trace!("markup::row: result=code");
        return result;
    }
    if let Some(rest) = line.strip_prefix('\u{e013}') {
        line = rest.strip_prefix('\u{e03e}').unwrap_or(rest).to_owned();
    }
    let pad = split_pad(&line);
    if let Some((joined, _, _)) = &pad {
        line = joined.clone();
    }
    let (wash, rest) = leading_hex(&line, DEADLINE).map_or((None, line.as_str()), |(hex, rest)| (Some(hex), rest));
    let (project, rest) = split_project(rest);
    let marker = rest.chars().next().filter(|first| row_color(*first).is_some());
    let mut plain = marker.map_or(rest, |marker| &rest[marker.len_utf8()..]).to_owned();
    let mut swaps = projects(&mut plain);
    swaps.extend(tags(&mut plain));
    swaps.extend(cells(&mut plain));
    let mut runs = runs(&mut plain);
    let map = marker.and_then(|marker| split_map(marker, &mut plain, &mut runs));
    let color = marker.and_then(row_color);
    let mut markup = match project {
        Some((hex, label)) => with_project(&mut plain, hex, label, color),
        None => colored(&plain, color),
    };
    swaps.extend(runs.into_iter().map(|(key, content, color)| Swap {
        key,
        markup: colored(&content, Some(color)),
        plain: content,
    }));
    for swap in &swaps {
        plain = plain.replace(&swap.key, &swap.plain);
        markup = markup.replace(&swap.key, &swap.markup);
    }
    if marker == Some(COUNTER) {
        markup = span("size=\"67%\"", &markup);
    }
    if let Some((_, spaces, pixels)) = pad {
        // The last blank is stretched, so the age starts on its measured column.
        let stretched = span(&format!("letter_spacing=\"{}\"", pixels * 1024), " ");
        plain = plain.replace(PAD, &" ".repeat(spaces));
        markup = markup.replace(PAD, &(" ".repeat(spaces.saturating_sub(1)) + &stretched));
    }
    if let Some(account) = account.filter(|account| !account.is_empty()) {
        plain = plain.replace('\u{e094}', &account);
        let badge = span("background=\"#3e203d\" foreground=\"#ffffff\"", &escape(&account));
        markup = markup.replace('\u{e094}', &badge);
    }
    if marker == Some(DONE) {
        markup = format!("<s>{markup}</s>");
    }
    markup = background(&plain, markup, wash);
    if let Some((text, styled)) = map {
        plain += &text;
        markup += &styled;
    }
    trace!("markup::row: result={} bytes", markup.len());
    (plain, markup)
}

/// Paint the background of a selected row or a row close to its deadline.
///
/// Nested backgrounds do not blend, so a selected deadline row gets a lighter wash.
///
/// Parameters: plain - visible row; markup - styled row; wash - deadline color.
/// Returns: the row with its background.
fn background(plain: &str, markup: String, wash: Option<&str>) -> String {
    trace!("markup::background: wash={wash:?}");
    let selected = plain.starts_with("▶ ") || plain.starts_with("▶⤷ ");
    let result = match wash {
        Some(hex) => {
            let hex = if selected { lighten(hex, LIGHTEN) } else { hex.to_owned() };
            span(&format!("background=\"#{hex}\" background_alpha=\"32768\""), &markup)
        }
        None if selected => span("background=\"#5e81ac\" background_alpha=\"16384\"", &markup),
        None => markup,
    };
    trace!("markup::background: result={} bytes", result.len());
    result
}

/// Find the color of a whole row.
///
/// Parameters: marker - first character of the row.
/// Returns: the color, or nothing for ordinary text.
fn row_color(marker: char) -> Option<&'static str> {
    trace!("markup::row_color: marker={marker:?}");
    let result = Some(match marker {
        '\u{e000}' => "#ff4d4d",
        '\u{e001}' => "#f5a742",
        '\u{e002}' => "#c8d94a",
        '\u{e003}' => "#5cd65c",
        DONE => "#9aa0aa",
        '\u{e007}' => "#6b7180",
        '\u{e008}' => "#eceff4",
        '\u{e00b}' => "#63e68b",
        '\u{e00c}' => "#ff6b78",
        '\u{e00d}' => "#b8bdc9",
        '\u{e00e}' => "#73c7ec",
        '\u{e023}' => "#c0a6e8",
        '\u{e02a}' => "#7fc7ff",
        '\u{e032}' => "#e0b8ff",
        '\u{e033}' => "#ffd28a",
        COUNTER => "#a5b0bd",
        _ => {
            trace!("markup::row_color: result=None");
            return None;
        }
    });
    trace!("markup::row_color: result={result:?}");
    result
}

/// Take the account name off the end of a row.
///
/// Parameters: line - row.
/// Returns: the row with a placeholder, and the account if it had one.
fn split_account(line: &str) -> (String, Option<String>) {
    trace!("markup::split_account: line={} bytes", line.len());
    let found = line.strip_suffix('\u{e093}').and_then(|line| line.rsplit_once('\u{e092}'));
    let result = match found {
        Some((head, account)) => (format!("{head}\u{e094}"), Some(account.to_owned())),
        None => (line.to_owned(), None),
    };
    trace!("markup::split_account: found={}", result.1.is_some());
    result
}

/// Read the visible part of a code row that carries its original text.
///
/// Parameters: line - row.
/// Returns: the visible text, or nothing when the row carries no valid code.
fn code_row(line: &str) -> Option<String> {
    trace!("markup::code_row: line={} bytes", line.len());
    let (encoded, visible) = line.strip_prefix(CODE)?.split_once('\u{e041}')?;
    let bytes = decode_base64(encoded)?;
    let result = String::from_utf8(bytes).ok().map(|_| visible.to_owned());
    trace!("markup::code_row: found={}", result.is_some());
    result
}

/// Decode strict base64 text.
///
/// Parameters: text - encoded text.
/// Returns: the bytes, or nothing when the text is malformed.
fn decode_base64(text: &str) -> Option<Vec<u8>> {
    trace!("markup::decode_base64: text={} bytes", text.len());
    let body = text.trim_end_matches('=');
    let padding = text.len() - body.len();
    if text.len() % 4 != 0 || padding > 2 {
        trace!("markup::decode_base64: result=None");
        return None;
    }
    let mut result = Vec::with_capacity(body.len() * 3 / 4);
    let (mut bits, mut count) = (0_u32, 0);
    for letter in body.bytes() {
        let value = match letter {
            b'A'..=b'Z' => letter - b'A',
            b'a'..=b'z' => letter - b'a' + 26,
            b'0'..=b'9' => letter - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            _ => {
                trace!("markup::decode_base64: result=None");
                return None;
            }
        };
        bits = bits << 6 | u32::from(value);
        count += 6;
        if count >= 8 {
            count -= 8;
            result.push((bits >> count) as u8);
        }
    }
    trace!("markup::decode_base64: result={} bytes", result.len());
    Some(result)
}

/// Replace the measured gap before an age with a placeholder.
///
/// Parameters: line - row.
/// Returns: the row, its number of blanks and the extra pixels, or nothing without a valid gap.
fn split_pad(line: &str) -> Option<(String, usize, i64)> {
    trace!("markup::split_pad: line={} bytes", line.len());
    let (head, rest) = line.split_once('\u{e023}')?;
    let (size, tail) = rest.split_once('\u{e024}')?;
    let (spaces, pixels) = size.split_once(',')?;
    let spaces: i64 = spaces.trim().parse().ok()?;
    let pixels = pixels.trim().parse().ok()?;
    let result = (format!("{head}{PAD}{tail}"), spaces.max(0) as usize, pixels);
    trace!("markup::split_pad: spaces={spaces} pixels={pixels}");
    Some(result)
}

/// Read a marker followed by six hex digits.
///
/// Parameters: text - text to read; marker - expected first character.
/// Returns: the digits and the text after them.
fn leading_hex(text: &str, marker: char) -> Option<(&str, &str)> {
    trace!("markup::leading_hex: marker={marker:?}");
    let rest = text.strip_prefix(marker)?;
    let hex = rest.get(..6).filter(|hex| hex.bytes().all(|digit| digit.is_ascii_hexdigit()));
    let result = hex.map(|hex| (hex, &rest[6..]));
    trace!("markup::leading_hex: found={}", result.is_some());
    result
}

/// Read a label that stands between two label markers.
///
/// Parameters: text - text after a project color.
/// Returns: the label, empty when there is none, and the text after it.
fn leading_label(text: &str) -> (&str, &str) {
    trace!("markup::leading_label: text={} bytes", text.len());
    let found = text.strip_prefix(LABEL).and_then(|rest| rest.split_once(LABEL));
    let result = found.unwrap_or(("", text));
    trace!("markup::leading_label: label={} bytes", result.0.len());
    result
}

/// Take the project color and label off the start of a row.
///
/// Any six characters count as the color here, as the rows have always been read.
///
/// Parameters: line - row.
/// Returns: the color and label if present, and the rest of the row.
fn split_project(line: &str) -> (Option<(&str, &str)>, &str) {
    trace!("markup::split_project: line={} bytes", line.len());
    let found = line.strip_prefix(LABEL).and_then(|rest| {
        let end = rest.char_indices().map(|(at, _)| at).chain([rest.len()]).nth(6)?;
        Some(rest.split_at(end))
    });
    let result = match found {
        Some((hex, rest)) => {
            let (label, rest) = leading_label(rest);
            (Some((hex, label)), rest)
        }
        None => (None, line),
    };
    trace!("markup::split_project: found={}", result.0.is_some());
    result
}

/// Style a row whose project square goes after the caret and pin.
///
/// Parameters: plain - row, updated here; hex - project color; label - project label;
///     color - color of the row.
/// Returns: the markup.
fn with_project(plain: &mut String, hex: &str, label: &str, color: Option<&str>) -> String {
    trace!("markup::with_project: hex={hex}");
    let caret = ["▶⤷ ", "▶ ", "  "].into_iter().find(|caret| plain.starts_with(caret)).unwrap_or("");
    let body = &plain[caret.len()..];
    let (pin, body) = match body.strip_prefix(PIN) {
        Some(rest) => (format!("{PIN} "), rest.strip_prefix(' ').unwrap_or(rest)),
        None => (String::new(), body),
    };
    let tint = format!("#{hex}");
    let label = if label.is_empty() { String::new() } else { format!("{label} ") };
    let mut result = colored(caret, color);
    if !pin.is_empty() {
        result += &colored(&pin, color);
    }
    if !label.is_empty() {
        result += &colored(&label, Some(&tint));
    }
    result += &format!("{} {}", colored("■", Some(&tint)), colored(body, color));
    *plain = format!("{caret}{pin}{label}■ {body}");
    trace!("markup::with_project: result={} bytes", result.len());
    result
}

/// Replace each run that `read` recognizes with a placeholder.
///
/// Parameters: plain - row, updated here; name - placeholder name; read - returns the
///     visible text, the markup and the text after a run that starts here.
/// Returns: the replaced runs in order.
fn replace_runs(plain: &mut String, name: &str, read: impl Fn(&str) -> Option<(String, String, &str)>) -> Vec<Swap> {
    trace!("markup::replace_runs: name={name}");
    let mut result: Vec<Swap> = Vec::new();
    let mut text = String::with_capacity(plain.len());
    let mut rest = plain.as_str();
    while let Some(first) = rest.chars().next() {
        if let Some((plain, markup, after)) = read(rest) {
            let key = format!("\0{name}{}\0", result.len());
            text += &key;
            result.push(Swap { key, plain, markup });
            rest = after;
        } else {
            text.push(first);
            rest = &rest[first.len_utf8()..];
        }
    }
    *plain = text;
    trace!("markup::replace_runs: result={}", result.len());
    result
}

/// Replace the project squares inside a row.
///
/// Parameters: plain - row, updated here.
/// Returns: the replaced squares.
fn projects(plain: &mut String) -> Vec<Swap> {
    trace!("markup::projects: plain={} bytes", plain.len());
    let result = replace_runs(plain, "PROJ", |text| {
        let (hex, rest) = leading_hex(text, LABEL)?;
        let (label, rest) = leading_label(rest);
        let label = if label.is_empty() { String::new() } else { format!("{label} ") };
        let tint = format!("#{hex}");
        let styled = if label.is_empty() { String::new() } else { colored(&label, Some(&tint)) };
        Some((format!("{label}■ "), format!("{styled}{} ", colored("■", Some(&tint))), rest))
    });
    trace!("markup::projects: result={}", result.len());
    result
}

/// Replace the tags and agent badges inside a row.
///
/// Parameters: plain - row, updated here.
/// Returns: the replaced names.
fn tags(plain: &mut String) -> Vec<Swap> {
    trace!("markup::tags: plain={} bytes", plain.len());
    let result = replace_runs(plain, "TAG", |text| {
        let badge = text.starts_with(BADGE);
        let (hex, rest) = leading_hex(text, if badge { BADGE } else { '\u{e005}' })?;
        let (name, rest) = rest.split_once('\u{e006}')?;
        let style = if badge { 'b' } else { 'i' };
        let styled = format!("<{style}>{}</{style}>", escape(name));
        Some((name.to_owned(), span(&format!("foreground=\"#{hex}\""), &styled), rest))
    });
    trace!("markup::tags: result={}", result.len());
    result
}

/// Replace the calendar squares and working times inside a row.
///
/// Parameters: plain - row, updated here.
/// Returns: the replaced squares.
fn cells(plain: &mut String) -> Vec<Swap> {
    trace!("markup::cells: plain={} bytes", plain.len());
    if !plain.contains(CELL) {
        trace!("markup::cells: result=0");
        return Vec::new();
    }
    let result = replace_runs(plain, "CELL", |text| {
        let runtime = text.strip_prefix(RUNTIME);
        let start = runtime.unwrap_or(text);
        let metered = start.strip_prefix(WEEK_FILL).and_then(number).filter(|(_, rest)| rest.starts_with(CELL));
        let (fill, start) = metered.map_or((None, start), |(fill, rest)| (Some(fill), rest));
        let (hex, rest) = leading_hex(start, CELL)?;
        let (opacity, rest) = number(rest)?;
        let end = rest.char_indices().map(|(at, _)| at).chain([rest.len()]).nth(CELL_WIDTH)?;
        let (label, rest) = rest.split_at(end);
        if runtime.is_some() {
            let label: String = label.chars().take(TOKEN_WIDTH).collect();
            let time = span(&format!("foreground=\"#{hex}\""), &format!("<b>{}</b>", escape(&label)));
            let meter = format!("background=\"#6e599e\" background_alpha=\"{}\"", fill.unwrap_or(0));
            return Some((label, span(&meter, &time), rest));
        }
        Some((label.to_owned(), square(hex, opacity, label, fill), rest))
    });
    trace!("markup::cells: result={}", result.len());
    result
}

/// Read a number of exactly five digits.
///
/// Parameters: text - text to read.
/// Returns: the number and the text after it.
fn number(text: &str) -> Option<(u32, &str)> {
    trace!("markup::number: text={} bytes", text.len());
    let digits = text.get(..5).filter(|digits| digits.bytes().all(|digit| digit.is_ascii_digit()));
    let result = digits.and_then(|digits| Some((digits.parse().ok()?, &text[5..])));
    trace!("markup::number: found={}", result.is_some());
    result
}

/// Style one calendar square.
///
/// Parameters: hex - paint color; opacity - paint opacity; label - text of the square;
///     fill - filled part of the weekly meter, if the square has one.
/// Returns: the markup.
fn square(hex: &str, opacity: u32, label: &str, fill: Option<u32>) -> String {
    trace!("markup::square: opacity={opacity} fill={fill:?}");
    let letters: Vec<char> = label.chars().collect();
    let split = if fill.is_some() { CELL_WIDTH - TOKEN_WIDTH } else { CELL_WIDTH };
    let (commits, tokens) = letters.split_at(split);
    let starred = if fill.is_some() { commits.contains(&'★') } else { opacity > 0 && commits[STAR.0] == '★' };
    let text = |letters: &[char]| escape(&letters.iter().collect::<String>());
    let mut result = if starred {
        let stars: String = commits[STAR.0..STAR.1].iter().collect();
        let stars = stars.trim_end();
        let end = STAR.0 + stars.chars().count();
        format!("{}{}{}", text(&commits[..STAR.0]), colored(stars, Some(STAR_COLOR)), text(&commits[end..]))
    } else {
        text(commits)
    };
    if opacity > 0 {
        let paint = format!("background=\"#{hex}\" background_alpha=\"{opacity}\" foreground=\"#0a1626\"");
        result = span(&paint, &result);
    }
    if let Some(fill) = fill {
        let mut count = span("foreground=\"#f5f5f5\"", &text(tokens));
        if fill > 0 {
            count = span(&format!("background=\"#164e63\" background_alpha=\"{fill}\""), &count);
        }
        result += &count;
    }
    trace!("markup::square: result={} bytes", result.len());
    result
}

/// Replace the colored runs inside a row.
///
/// Parameters: plain - row, updated here.
/// Returns: placeholder, text and color of each run.
fn runs(plain: &mut String) -> Vec<(String, String, &'static str)> {
    trace!("markup::runs: plain={} bytes", plain.len());
    let mut result = Vec::new();
    let mut text = String::with_capacity(plain.len());
    let mut rest = plain.as_str();
    while let Some(first) = rest.chars().next() {
        let after = &rest[first.len_utf8()..];
        let run = RUNS.iter().chain([&REVIEWED_RUN]).find(|run| run.0 == first);
        if let Some((run, (content, tail))) = run.and_then(|run| Some((run, after.split_once(run.1)?))) {
            let key = format!("\0FG{}\0", result.len());
            text += &key;
            result.push((key, content.to_owned(), run.2));
            rest = tail;
        } else {
            text.push(first);
            rest = after;
        }
    }
    *plain = text;
    trace!("markup::runs: result={}", result.len());
    result
}

/// Take the map column off the end of a review row, so its cursor moves on its own.
///
/// Parameters: marker - row marker; plain - row, updated here; runs - colored runs, updated here.
/// Returns: the text and markup of the map column.
fn split_map(marker: char, plain: &mut String, runs: &mut Vec<(String, String, &'static str)>) -> Option<(String, String)> {
    trace!("markup::split_map: marker={marker:?}");
    let (key, _, color) = runs.last()?;
    let suffix = format!(" │ {key}");
    let review = ('\u{e00b}'..='\u{e00e}').contains(&marker);
    if !review || ![PENDING, REVIEWED].contains(color) || !plain.ends_with(&suffix) {
        trace!("markup::split_map: result=None");
        return None;
    }
    plain.truncate(plain.len() - suffix.len());
    let (_, cell, color) = runs.pop()?;
    let result = (format!(" │ {cell}"), format!(" │ {}", colored(&cell, Some(color))));
    trace!("markup::split_map: result={} bytes", result.1.len());
    Some(result)
}

/// Move a color towards white.
///
/// Parameters: hex - six hex digits; amount - part of the way, from 0 to 1.
/// Returns: the new color.
fn lighten(hex: &str, amount: f64) -> String {
    trace!("markup::lighten: hex={hex} amount={amount}");
    let channels = [0, 2, 4].map(|at| f64::from(u8::from_str_radix(&hex[at..at + 2], 16).unwrap_or(0)));
    let result: String =
        channels.map(|level| format!("{:02x}", (level + (255.0 - level) * amount).round_ties_even() as u8)).concat();
    trace!("markup::lighten: result={result}");
    result
}

/// Escape text for markup.
///
/// Parameters: text - plain text.
/// Returns: the escaped text.
fn escape(text: &str) -> String {
    trace!("markup::escape: text={} bytes", text.len());
    let mut result = String::with_capacity(text.len());
    for letter in text.chars() {
        match letter {
            '&' => result += "&amp;",
            '<' => result += "&lt;",
            '>' => result += "&gt;",
            '"' => result += "&quot;",
            '\'' => result += "&#x27;",
            _ => result.push(letter),
        }
    }
    trace!("markup::escape: result={} bytes", result.len());
    result
}

/// Escape text and color it.
///
/// Parameters: text - plain text; color - text color, if any.
/// Returns: the markup.
fn colored(text: &str, color: Option<&str>) -> String {
    trace!("markup::colored: color={color:?}");
    let text = escape(text);
    let result = match color {
        Some(color) => span(&format!("foreground=\"{color}\""), &text),
        None => text,
    };
    trace!("markup::colored: result={} bytes", result.len());
    result
}

/// Wrap markup in a span.
///
/// Parameters: style - attributes of the span; markup - contents.
/// Returns: the span.
fn span(style: &str, markup: &str) -> String {
    trace!("markup::span: style={style}");
    let result = format!("<span {style}>{markup}</span>");
    trace!("markup::span: result={} bytes", result.len());
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Markers become styles, and plain text is escaped.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn styles_rows() {
        trace!("styles_rows: parameters=none");
        let cases = [
            ("a & <b>", "a & <b>", "a &amp; &lt;b&gt;"),
            ("\u{e000}late", "late", "<span foreground=\"#ff4d4d\">late</span>"),
            ("\u{e004}ok", "ok", "<s><span foreground=\"#9aa0aa\">ok</span></s>"),
            ("\u{e00f}ff0000x", "■ x", "<span foreground=\"#ff0000\">■</span> x"),
            ("\u{e005}00ff00web\u{e006}!", "web!", "<span foreground=\"#00ff00\"><i>web</i></span>!"),
            ("\u{e010}000000▶ x", "▶ x", "<span background=\"#474747\" background_alpha=\"32768\">▶ x</span>"),
            ("a\u{e023}2,3\u{e024}b", "a  b", "a <span letter_spacing=\"3072\"> </span>b"),
            ("\u{e040}aGk=\u{e041}hi", "hi", "<span foreground=\"#b9e4f4\">hi</span>"),
        ];
        for (line, plain, markup) in cases {
            assert_eq!(row(line), (plain.to_owned(), markup.to_owned()), "{line:?}");
        }
        trace!("styles_rows: result=()");
    }

    /// Incomplete markers stay in the text and break nothing.
    ///
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn keeps_incomplete_markers() {
        trace!("keeps_incomplete_markers: parameters=none");
        for line in ["x\u{e00f}ff", "x\u{e005}ff0000web", "x\u{e02c}ff0000123", "x\u{e011}open", "x\u{e023}a,b\u{e024}", "\u{e040}*\u{e041}x"] {
            assert_eq!(row(line).0, line, "{line:?}");
        }
        trace!("keeps_incomplete_markers: result=()");
    }

    /// A selected row blends its wash toward white.
    ///
    /// Parameters: None.
    /// Returns: None.
    #[test]
    fn lightens_colors() {
        trace!("lightens_colors: parameters=none");
        for (color, amount, expected) in [
            ("000000", 0.0, "000000"),
            ("000000", 1.0, "ffffff"),
            ("cc3d3d", 0.5, "e69e9e"),
        ] {
            assert_eq!(lighten(color, amount), expected);
        }
        trace!("lightens_colors: result=()");
    }
}
