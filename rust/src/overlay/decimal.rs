//! Arbitrary-length signed decimal arithmetic for review overlay dimensions.
//!
//! This owner uses only `std`, performs no I/O, and emits no diagnostics so it
//! can be tested directly with rustc and called from latency-sensitive paths.

use std::cmp::Ordering;

/// A normalized signed integer with arbitrary-length decimal digits.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct DecimalInt {
    negative: bool,
    digits: String,
}

impl DecimalInt {
    /// Parse an optional sign followed by ASCII decimal digits.
    /// Parameters: text - signed decimal input, optionally with leading zeros.
    /// Returns: the normalized integer or a malformed-input error.
    pub fn parse(text: &str) -> Result<Self, String> {
        let (negative, digits) = match text.as_bytes().first() {
            Some(b'-') => (true, &text[1..]),
            Some(b'+') => (false, &text[1..]),
            _ => (false, text),
        };
        if digits.is_empty() || !digits.bytes().all(|digit| digit.is_ascii_digit()) {
            return Err("expected an optional sign followed by decimal digits".to_owned());
        }
        Ok(Self::from_parts(negative, digits.to_owned()))
    }

    /// Build a normalized value and canonicalize signed zero.
    /// Parameters: negative - requested sign; digits - unsigned decimal digits.
    /// Returns: a value without leading zeros or a negative zero.
    fn from_parts(negative: bool, digits: String) -> Self {
        let trimmed = digits.trim_start_matches('0');
        let normalized = if trimmed.is_empty() { "0" } else { trimmed };
        Self {
            negative: negative && normalized != "0",
            digits: normalized.to_owned(),
        }
    }

    /// Render the normalized signed integer.
    /// Parameters: self - value to render.
    /// Returns: decimal text with no leading zeros and no negative zero.
    pub fn as_string(&self) -> String {
        if self.negative {
            format!("-{}", self.digits)
        } else {
            self.digits.clone()
        }
    }

    /// Add 25 using signed-magnitude decimal arithmetic.
    /// Parameters: self - value to increment.
    /// Returns: the exact arbitrary-length sum.
    pub fn add_25(&self) -> Self {
        const TWENTY_FIVE: &str = "25";
        if !self.negative {
            return Self::from_parts(false, add_absolute(&self.digits, TWENTY_FIVE));
        }
        match compare_absolute(&self.digits, TWENTY_FIVE) {
            Ordering::Greater => {
                Self::from_parts(true, subtract_absolute(&self.digits, TWENTY_FIVE))
            }
            Ordering::Equal => Self::from_parts(false, "0".to_owned()),
            Ordering::Less => Self::from_parts(false, subtract_absolute(TWENTY_FIVE, &self.digits)),
        }
    }

    /// Divide by 50 with Python floor semantics for negative values.
    /// Parameters: self - dividend.
    /// Returns: the exact floor quotient; negative remainders round away from zero.
    pub fn divide_floor_50(&self) -> Self {
        let mut quotient = String::with_capacity(self.digits.len());
        let mut remainder = 0_u32;
        for digit in self.digits.bytes() {
            let current = remainder * 10 + u32::from(digit - b'0');
            let next = current / 50;
            if !quotient.is_empty() || next != 0 {
                quotient.push(char::from(b'0' + next as u8));
            }
            remainder = current % 50;
        }
        if quotient.is_empty() {
            quotient.push('0');
        }
        if self.negative && remainder != 0 {
            quotient = add_absolute(&quotient, "1");
        }
        Self::from_parts(self.negative, quotient)
    }
}

/// Compute `(pixels + 25) // 50` exactly for a decimal integer.
/// Parameters: text - signed arbitrary-length decimal input.
/// Returns: the exact floor quotient as decimal text or a malformed-input error.
pub fn review_inset(text: &str) -> Result<String, String> {
    let value = DecimalInt::parse(text)?;
    Ok(value.add_25().divide_floor_50().as_string())
}

/// Compare normalized unsigned decimal magnitudes.
/// Parameters: left - first magnitude; right - second magnitude.
/// Returns: their numeric ordering.
fn compare_absolute(left: &str, right: &str) -> Ordering {
    left.len().cmp(&right.len()).then_with(|| left.cmp(right))
}

/// Add two normalized unsigned decimal magnitudes.
/// Parameters: left - first magnitude; right - second magnitude.
/// Returns: their exact sum without leading zeros.
fn add_absolute(left: &str, right: &str) -> String {
    let mut left_index = left.len();
    let mut right_index = right.len();
    let mut carry = 0_u8;
    let mut result = Vec::with_capacity(left.len().max(right.len()) + 1);
    while left_index != 0 || right_index != 0 || carry != 0 {
        let left_digit = take_digit(left, &mut left_index);
        let right_digit = take_digit(right, &mut right_index);
        let sum = left_digit + right_digit + carry;
        result.push(b'0' + sum % 10);
        carry = sum / 10;
    }
    result.reverse();
    String::from_utf8(result).expect("decimal digits are valid UTF-8")
}

/// Subtract the smaller normalized magnitude from the larger one.
/// Parameters: larger - minuend; smaller - subtrahend no greater than larger.
/// Returns: their exact difference, possibly with leading zeros for the caller to normalize.
fn subtract_absolute(larger: &str, smaller: &str) -> String {
    let mut larger_index = larger.len();
    let mut smaller_index = smaller.len();
    let mut borrow = 0_i16;
    let mut result = Vec::with_capacity(larger.len());
    while larger_index != 0 {
        let left_digit = take_digit(larger, &mut larger_index);
        let right_digit = take_digit(smaller, &mut smaller_index);
        let mut digit = i16::from(left_digit) - i16::from(right_digit) - borrow;
        if digit < 0 {
            digit += 10;
            borrow = 1;
        } else {
            borrow = 0;
        }
        result.push(b'0' + digit as u8);
    }
    result.reverse();
    String::from_utf8(result).expect("decimal digits are valid UTF-8")
}

/// Read one least-significant digit, or zero after the input is exhausted.
/// Parameters: digits - unsigned decimal input; index - current end offset.
/// Returns: the next digit from right to left.
fn take_digit(digits: &str, index: &mut usize) -> u8 {
    if *index == 0 {
        return 0;
    }
    *index -= 1;
    digits.as_bytes()[*index] - b'0'
}

#[cfg(test)]
mod tests {
    use super::{review_inset, DecimalInt};

    /// Check optional signs, leading zeros and signed-zero normalization.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn parses_signs_and_leading_zeros() {
        for (input, expected) in [
            ("0", "0"),
            ("-0", "0"),
            ("+0", "0"),
            ("000123", "123"),
            ("+000123", "123"),
            ("-000123", "-123"),
        ] {
            assert_eq!(DecimalInt::parse(input).unwrap().as_string(), expected);
        }
    }

    /// Check signed-magnitude addition around zero and ordinary values.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn adds_twenty_five_with_signed_magnitude() {
        for (input, expected) in [
            ("0", "25"),
            ("25", "50"),
            ("-25", "0"),
            ("-24", "1"),
            ("-26", "-1"),
            ("-100", "-75"),
            ("100", "125"),
        ] {
            assert_eq!(
                DecimalInt::parse(input).unwrap().add_25().as_string(),
                expected
            );
        }
    }

    /// Check positive division and negative floor behavior at remainders.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn divides_with_python_floor_semantics() {
        for (input, expected) in [
            ("0", "0"),
            ("49", "0"),
            ("50", "1"),
            ("51", "1"),
            ("99", "1"),
            ("100", "2"),
            ("-1", "-1"),
            ("-49", "-1"),
            ("-50", "-1"),
            ("-51", "-2"),
            ("-99", "-2"),
            ("-100", "-2"),
            ("-101", "-3"),
        ] {
            assert_eq!(
                DecimalInt::parse(input)
                    .unwrap()
                    .divide_floor_50()
                    .as_string(),
                expected
            );
        }
    }

    /// Check the public arithmetic path at the saved Python boundaries.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn computes_review_inset_boundaries() {
        for (input, expected) in [
            ("0", "0"),
            ("24", "0"),
            ("25", "1"),
            ("74", "1"),
            ("75", "2"),
            ("1920", "38"),
            ("1080", "22"),
            ("-26", "-1"),
            ("-76", "-2"),
            ("+00025", "1"),
            ("-00025", "0"),
        ] {
            assert_eq!(review_inset(input).unwrap(), expected, "input={input}");
        }
    }

    /// Check exact positive and negative values beyond 2^128.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn computes_huge_review_inset_exactly() {
        for (input, expected) in [
            (
                "10000000000000000000000000000000000000007",
                "200000000000000000000000000000000000000",
            ),
            (
                "-10000000000000000000000000000000000000007",
                "-200000000000000000000000000000000000000",
            ),
            (
                "1461501637330902918203684832716283019655932542979",
                "29230032746618058364073696654325660393118650860",
            ),
            (
                "-1461501637330902918203684832716283019655932542979",
                "-29230032746618058364073696654325660393118650860",
            ),
        ] {
            assert_eq!(review_inset(input).unwrap(), expected, "input={input}");
        }
    }

    /// Check rejection of empty, signed-only, partial and non-decimal forms.
    /// Parameters: none.
    /// Returns: None.
    #[test]
    fn rejects_malformed_decimal_input() {
        for input in [
            "", "+", "-", " ", " 1", "1 ", "1.0", "1e3", "12x", "--1", "++1", "+-1", "0x10",
            "1_000", "１２",
        ] {
            assert!(DecimalInt::parse(input).is_err(), "input={input:?}");
            assert!(review_inset(input).is_err(), "input={input:?}");
        }
    }
}
