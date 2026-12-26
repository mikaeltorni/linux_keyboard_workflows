//! Python-compatible Unicode digit classification and arbitrary-length decimals.
use super::super::Outcome;
use crate::trace;

/// Zero codepoints for the identical Unicode 15.0 and 15.1 decimal-digit blocks.
const DECIMAL_ZEROS_15: &[u32] = &[
    0x30, 0x660, 0x6F0, 0x7C0, 0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66,
    0xDE6, 0xE50, 0xED0, 0xF20, 0x1040, 0x1090, 0x17E0, 0x1810, 0x1946, 0x19D0, 0x1A80, 0x1A90,
    0x1B50, 0x1BB0, 0x1C40, 0x1C50, 0xA620, 0xA8D0, 0xA900, 0xA9D0, 0xA9F0, 0xAA50, 0xABF0, 0xFF10,
    0x104A0, 0x10D30, 0x11066, 0x110F0, 0x11136, 0x111D0, 0x112F0, 0x11450, 0x114D0, 0x11650,
    0x116C0, 0x11730, 0x118E0, 0x11950, 0x11C50, 0x11D50, 0x11DA0, 0x11F50, 0x16A60, 0x16AC0,
    0x16B50, 0x1D7CE, 0x1D7D8, 0x1D7E2, 0x1D7EC, 0x1D7F6, 0x1E140, 0x1E2F0, 0x1E4F0, 0x1E950,
    0x1FBF0,
];

/// Inclusive Unicode 15.0/15.1 ranges for which Python str.isdigit() is true.
const DIGIT_RANGES_15: &[(u32, u32)] = &[
    (0x30, 0x39),
    (0xB2, 0xB3),
    (0xB9, 0xB9),
    (0x660, 0x669),
    (0x6F0, 0x6F9),
    (0x7C0, 0x7C9),
    (0x966, 0x96F),
    (0x9E6, 0x9EF),
    (0xA66, 0xA6F),
    (0xAE6, 0xAEF),
    (0xB66, 0xB6F),
    (0xBE6, 0xBEF),
    (0xC66, 0xC6F),
    (0xCE6, 0xCEF),
    (0xD66, 0xD6F),
    (0xDE6, 0xDEF),
    (0xE50, 0xE59),
    (0xED0, 0xED9),
    (0xF20, 0xF29),
    (0x1040, 0x1049),
    (0x1090, 0x1099),
    (0x1369, 0x1371),
    (0x17E0, 0x17E9),
    (0x1810, 0x1819),
    (0x1946, 0x194F),
    (0x19D0, 0x19DA),
    (0x1A80, 0x1A89),
    (0x1A90, 0x1A99),
    (0x1B50, 0x1B59),
    (0x1BB0, 0x1BB9),
    (0x1C40, 0x1C49),
    (0x1C50, 0x1C59),
    (0x2070, 0x2070),
    (0x2074, 0x2079),
    (0x2080, 0x2089),
    (0x2460, 0x2468),
    (0x2474, 0x247C),
    (0x2488, 0x2490),
    (0x24EA, 0x24EA),
    (0x24F5, 0x24FD),
    (0x24FF, 0x24FF),
    (0x2776, 0x277E),
    (0x2780, 0x2788),
    (0x278A, 0x2792),
    (0xA620, 0xA629),
    (0xA8D0, 0xA8D9),
    (0xA900, 0xA909),
    (0xA9D0, 0xA9D9),
    (0xA9F0, 0xA9F9),
    (0xAA50, 0xAA59),
    (0xABF0, 0xABF9),
    (0xFF10, 0xFF19),
    (0x104A0, 0x104A9),
    (0x10A40, 0x10A43),
    (0x10D30, 0x10D39),
    (0x10E60, 0x10E68),
    (0x11052, 0x1105A),
    (0x11066, 0x1106F),
    (0x110F0, 0x110F9),
    (0x11136, 0x1113F),
    (0x111D0, 0x111D9),
    (0x112F0, 0x112F9),
    (0x11450, 0x11459),
    (0x114D0, 0x114D9),
    (0x11650, 0x11659),
    (0x116C0, 0x116C9),
    (0x11730, 0x11739),
    (0x118E0, 0x118E9),
    (0x11950, 0x11959),
    (0x11C50, 0x11C59),
    (0x11D50, 0x11D59),
    (0x11DA0, 0x11DA9),
    (0x11F50, 0x11F59),
    (0x16A60, 0x16A69),
    (0x16AC0, 0x16AC9),
    (0x16B50, 0x16B59),
    (0x1D7CE, 0x1D7FF),
    (0x1E140, 0x1E149),
    (0x1E2F0, 0x1E2F9),
    (0x1E4F0, 0x1E4F9),
    (0x1E950, 0x1E959),
    (0x1F100, 0x1F10A),
    (0x1FBF0, 0x1FBF9),
];

/// Zero codepoints for every Unicode 16.0 decimal-digit block accepted by Python.
const DECIMAL_ZEROS_16: &[u32] = &[
    0x30, 0x660, 0x6F0, 0x7C0, 0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66,
    0xDE6, 0xE50, 0xED0, 0xF20, 0x1040, 0x1090, 0x17E0, 0x1810, 0x1946, 0x19D0, 0x1A80, 0x1A90,
    0x1B50, 0x1BB0, 0x1C40, 0x1C50, 0xA620, 0xA8D0, 0xA900, 0xA9D0, 0xA9F0, 0xAA50, 0xABF0, 0xFF10,
    0x104A0, 0x10D30, 0x10D40, 0x11066, 0x110F0, 0x11136, 0x111D0, 0x112F0, 0x11450, 0x114D0,
    0x11650, 0x116C0, 0x116D0, 0x116DA, 0x11730, 0x118E0, 0x11950, 0x11BF0, 0x11C50, 0x11D50,
    0x11DA0, 0x11F50, 0x16130, 0x16A60, 0x16AC0, 0x16B50, 0x16D70, 0x1CCF0, 0x1D7CE, 0x1D7D8,
    0x1D7E2, 0x1D7EC, 0x1D7F6, 0x1E140, 0x1E2F0, 0x1E4F0, 0x1E5F1, 0x1E950, 0x1FBF0,
];

/// Inclusive Unicode 16.0 codepoint ranges for which Python str.isdigit() is true.
const DIGIT_RANGES_16: &[(u32, u32)] = &[
    (0x30, 0x39),
    (0xB2, 0xB3),
    (0xB9, 0xB9),
    (0x660, 0x669),
    (0x6F0, 0x6F9),
    (0x7C0, 0x7C9),
    (0x966, 0x96F),
    (0x9E6, 0x9EF),
    (0xA66, 0xA6F),
    (0xAE6, 0xAEF),
    (0xB66, 0xB6F),
    (0xBE6, 0xBEF),
    (0xC66, 0xC6F),
    (0xCE6, 0xCEF),
    (0xD66, 0xD6F),
    (0xDE6, 0xDEF),
    (0xE50, 0xE59),
    (0xED0, 0xED9),
    (0xF20, 0xF29),
    (0x1040, 0x1049),
    (0x1090, 0x1099),
    (0x1369, 0x1371),
    (0x17E0, 0x17E9),
    (0x1810, 0x1819),
    (0x1946, 0x194F),
    (0x19D0, 0x19DA),
    (0x1A80, 0x1A89),
    (0x1A90, 0x1A99),
    (0x1B50, 0x1B59),
    (0x1BB0, 0x1BB9),
    (0x1C40, 0x1C49),
    (0x1C50, 0x1C59),
    (0x2070, 0x2070),
    (0x2074, 0x2079),
    (0x2080, 0x2089),
    (0x2460, 0x2468),
    (0x2474, 0x247C),
    (0x2488, 0x2490),
    (0x24EA, 0x24EA),
    (0x24F5, 0x24FD),
    (0x24FF, 0x24FF),
    (0x2776, 0x277E),
    (0x2780, 0x2788),
    (0x278A, 0x2792),
    (0xA620, 0xA629),
    (0xA8D0, 0xA8D9),
    (0xA900, 0xA909),
    (0xA9D0, 0xA9D9),
    (0xA9F0, 0xA9F9),
    (0xAA50, 0xAA59),
    (0xABF0, 0xABF9),
    (0xFF10, 0xFF19),
    (0x104A0, 0x104A9),
    (0x10A40, 0x10A43),
    (0x10D30, 0x10D39),
    (0x10D40, 0x10D49),
    (0x10E60, 0x10E68),
    (0x11052, 0x1105A),
    (0x11066, 0x1106F),
    (0x110F0, 0x110F9),
    (0x11136, 0x1113F),
    (0x111D0, 0x111D9),
    (0x112F0, 0x112F9),
    (0x11450, 0x11459),
    (0x114D0, 0x114D9),
    (0x11650, 0x11659),
    (0x116C0, 0x116C9),
    (0x116D0, 0x116E3),
    (0x11730, 0x11739),
    (0x118E0, 0x118E9),
    (0x11950, 0x11959),
    (0x11BF0, 0x11BF9),
    (0x11C50, 0x11C59),
    (0x11D50, 0x11D59),
    (0x11DA0, 0x11DA9),
    (0x11F50, 0x11F59),
    (0x16130, 0x16139),
    (0x16A60, 0x16A69),
    (0x16AC0, 0x16AC9),
    (0x16B50, 0x16B59),
    (0x16D70, 0x16D79),
    (0x1CCF0, 0x1CCF9),
    (0x1D7CE, 0x1D7FF),
    (0x1E140, 0x1E149),
    (0x1E2F0, 0x1E2F9),
    (0x1E4F0, 0x1E4F9),
    (0x1E5F1, 0x1E5FA),
    (0x1E950, 0x1E959),
    (0x1F100, 0x1F10A),
    (0x1FBF0, 0x1FBF9),
];

/// Versioned classification tables matching one Python unicodedata release.
#[derive(Clone, Copy, Debug)]
pub struct Tables {
    decimal_zeros: &'static [u32],
    digit_ranges: &'static [(u32, u32)],
}

/// Select explicit digit tables instead of silently misclassifying unknown Unicode versions.
/// Parameters: version - Python unicodedata.unidata_version value.
/// Returns: the matching tables or a deliberate unsupported-version error.
pub fn for_version(version: &str) -> Outcome<Tables> {
    trace!("unicode_digit::for_version: version={version}");
    let result = match version {
        "15.0.0" | "15.1.0" => Tables {
            decimal_zeros: DECIMAL_ZEROS_15,
            digit_ranges: DIGIT_RANGES_15,
        },
        "16.0.0" => Tables {
            decimal_zeros: DECIMAL_ZEROS_16,
            digit_ranges: DIGIT_RANGES_16,
        },
        _ => {
            return Err(format!(
                "unsupported Unicode version {version}; expected 15.0.0, 15.1.0, or 16.0.0"
            ));
        }
    };
    trace!("unicode_digit::for_version: result=selected");
    Ok(result)
}

/// An arbitrary-length nonnegative decimal integer without leading zeroes.
#[derive(Debug)]
pub struct Decimal {
    digits: Vec<u8>,
}

impl Decimal {
    /// Compare against a canonical ASCII decimal threshold without bounded conversion.
    /// Parameters: self - arbitrary-length value; threshold - canonical decimal text.
    /// Returns: whether self is greater than or equal to threshold.
    pub fn at_least(&self, threshold: &str) -> bool {
        trace!(
            "Decimal::at_least: digits={} threshold={threshold}",
            self.digits.len()
        );
        let threshold = threshold.as_bytes();
        let result = self.digits.len() > threshold.len()
            || (self.digits.len() == threshold.len() && self.digits.as_slice() >= threshold);
        trace!("Decimal::at_least: result={result}");
        result
    }

    /// Convert a value already proven to fit the required bounded threshold.
    /// Parameters: self - value bounded by the caller's preceding comparison.
    /// Returns: its u64 value.
    pub fn bounded(&self) -> u64 {
        trace!("Decimal::bounded: digits={}", self.digits.len());
        let result = self
            .digits
            .iter()
            .fold(0_u64, |value, digit| value * 10 + u64::from(*digit - b'0'));
        trace!("Decimal::bounded: result={result}");
        result
    }
}

/// Return the value of one Unicode decimal digit, excluding other digit-like characters.
/// Parameters: tables - explicit Unicode version tables; character - possible decimal digit.
/// Returns: zero through nine, or none when Python int() would reject it.
fn decimal_digit(tables: Tables, character: char) -> Option<u8> {
    trace!("unicode_digit::decimal_digit: character={character:?}");
    let code = character as u32;
    let result = tables.decimal_zeros.iter().find_map(|zero| {
        let offset = code.checked_sub(*zero)?;
        (offset < 10).then_some(offset as u8)
    });
    trace!("unicode_digit::decimal_digit: result={result:?}");
    result
}

/// Check Python str.isdigit() semantics for a complete string.
/// Parameters: tables - explicit Unicode version tables; value - possible digit string.
/// Returns: whether every character is a Python digit and the string is nonempty.
pub fn is_digit(tables: Tables, value: &str) -> bool {
    trace!("unicode_digit::is_digit: length={}", value.chars().count());
    let result = !value.is_empty()
        && value.chars().all(|character| {
            let code = character as u32;
            tables
                .digit_ranges
                .iter()
                .any(|(start, end)| (*start..=*end).contains(&code))
        });
    trace!("unicode_digit::is_digit: result={result}");
    result
}

/// Convert decimal text with Python's configurable integer-string digit limit.
/// Parameters: tables - explicit Unicode version tables; value - digit text;
/// max_digits - active limit, or zero for unlimited.
/// Returns: normalized arbitrary-length digits or the conversion error.
pub fn decimal(tables: Tables, value: &str, max_digits: usize) -> Outcome<Decimal> {
    trace!(
        "unicode_digit::decimal: length={} max_digits={max_digits}",
        value.chars().count()
    );
    let count = value.chars().count();
    if max_digits > 0 && count > max_digits {
        return Err(format!(
            "Exceeds the limit ({max_digits} digits) for integer string conversion: value has {count} digits; use sys.set_int_max_str_digits() to increase the limit"
        ));
    }
    let mut digits = Vec::new();
    for character in value.chars() {
        let digit = decimal_digit(tables, character).ok_or("notify_before must be HH:MM:SS")?;
        digits.push(b'0' + digit);
    }
    if digits.is_empty() {
        return Err("notify_before must be HH:MM:SS".into());
    }
    let first = digits
        .iter()
        .position(|digit| *digit != b'0')
        .unwrap_or(digits.len() - 1);
    let result = Decimal {
        digits: digits[first..].to_vec(),
    };
    trace!(
        "unicode_digit::decimal: result_length={}",
        result.digits.len()
    );
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Verify explicit version selection, digit-like classification, and conversion limits.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn classifies_versioned_digits_and_limits() {
        trace!("classifies_versioned_digits_and_limits: parameters=none");
        let unicode_15 = for_version("15.1.0").unwrap();
        let unicode_16 = for_version("16.0.0").unwrap();
        assert!(!is_digit(unicode_16, "００:۰۰"));
        assert!(is_digit(unicode_16, "²0"));
        assert!(decimal(unicode_16, "²0", 4300).is_err());
        assert_eq!(decimal(unicode_16, "００１", 4300).unwrap().bounded(), 1);
        for character in ["\u{1CCF0}", "\u{1E5F1}", "\u{10D40}"] {
            assert!(!is_digit(unicode_15, character));
            assert!(decimal(unicode_15, character, 4300).is_err());
            assert!(is_digit(unicode_16, character));
            assert_eq!(decimal(unicode_16, character, 4300).unwrap().bounded(), 0);
        }
        assert!(for_version("15.0.0").is_ok());
        assert_eq!(
            for_version("17.0.0").unwrap_err(),
            "unsupported Unicode version 17.0.0; expected 15.0.0, 15.1.0, or 16.0.0"
        );
        let value = "1".repeat(4301);
        assert_eq!(
            decimal(unicode_16, &value, 4300).unwrap_err(),
            "Exceeds the limit (4300 digits) for integer string conversion: value has 4301 digits; use sys.set_int_max_str_digits() to increase the limit"
        );
        assert_eq!(decimal(unicode_16, &value, 0).unwrap().digits.len(), 4301);
        trace!("classifies_versioned_digits_and_limits: result=ok");
    }
}
