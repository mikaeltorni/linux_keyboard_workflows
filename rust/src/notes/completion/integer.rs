//! Signed arbitrary-precision integers for project completion arithmetic.
//!
//! Limb helpers intentionally emit no per-iteration diagnostics. Public parsing,
//! formatting, and completion operations trace sizes rather than numeric values.

use crate::trace;
use std::cmp::Ordering;

/// A signed magnitude with little-endian base-2^32 limbs.
#[derive(Clone, Debug, Eq, PartialEq)]
pub(super) struct Integer {
    negative: bool,
    limbs: Vec<u32>,
}

impl Integer {
    /// Construct zero.
    /// Parameters: none.
    /// Returns: a canonical zero.
    pub(super) fn zero() -> Self {
        Self {
            negative: false,
            limbs: Vec::new(),
        }
    }

    /// Construct a nonnegative value from a machine integer.
    /// Parameters: value - unsigned 64-bit input.
    /// Returns: the corresponding arbitrary-precision integer.
    pub(super) fn from_u64(value: u64) -> Self {
        let limbs = if value == 0 {
            Vec::new()
        } else if value >> 32 == 0 {
            vec![value as u32]
        } else {
            vec![value as u32, (value >> 32) as u32]
        };
        Self {
            negative: false,
            limbs,
        }
    }

    /// Normalize limb length and signed zero.
    /// Parameters: negative - requested sign; limbs - little-endian magnitude.
    /// Returns: a canonical integer.
    fn from_parts(negative: bool, mut limbs: Vec<u32>) -> Self {
        while limbs.last() == Some(&0) {
            limbs.pop();
        }
        let negative = negative && !limbs.is_empty();
        Self { negative, limbs }
    }

    /// Parse an optional sign followed by ASCII decimal digits.
    /// Parameters: text - signed arbitrary-precision decimal input.
    /// Returns: the parsed integer or a malformed-input error.
    pub(super) fn parse(text: &str) -> Result<Self, String> {
        trace!("completion::integer::parse: length={}", text.len());
        let (negative, digits) = match text.as_bytes().first() {
            Some(b'-') => (true, &text[1..]),
            Some(b'+') => (false, &text[1..]),
            _ => (false, text),
        };
        if digits.is_empty() || !digits.bytes().all(|digit| digit.is_ascii_digit()) {
            return Err("expected an optional sign followed by decimal digits".to_owned());
        }
        let mut result = Self::zero();
        for digit in digits.bytes() {
            result.mul_add_small(10, u32::from(digit - b'0'));
        }
        result.negative = negative && !result.is_zero();
        trace!("completion::integer::parse: limbs={}", result.limbs.len());
        Ok(result)
    }

    /// Check for zero.
    /// Parameters: self - value to inspect.
    /// Returns: whether the magnitude is empty.
    pub(super) fn is_zero(&self) -> bool {
        self.limbs.is_empty()
    }

    /// Check for a negative value.
    /// Parameters: self - value to inspect.
    /// Returns: whether the sign is negative.
    pub(super) fn is_negative(&self) -> bool {
        self.negative
    }

    /// Clamp a value at zero.
    /// Parameters: self - value to clamp.
    /// Returns: zero for negative inputs, otherwise the same value.
    pub(super) fn max_zero(&self) -> Self {
        if self.negative {
            Self::zero()
        } else {
            self.clone()
        }
    }

    /// Return the sign-broken magnitude bit length.
    /// Parameters: self - value to measure.
    /// Returns: zero for zero, otherwise the highest set bit plus one.
    pub(super) fn bit_len(&self) -> usize {
        self.limbs.last().map_or(0, |last| {
            (self.limbs.len() - 1) * 32 + (32 - last.leading_zeros() as usize)
        })
    }

    /// Read one magnitude bit.
    /// Parameters: self - value to inspect; index - zero-based bit index.
    /// Returns: whether the indexed bit is set.
    pub(super) fn bit(&self, index: usize) -> bool {
        self.limbs
            .get(index / 32)
            .is_some_and(|limb| limb & (1 << (index % 32)) != 0)
    }

    /// Set one magnitude bit.
    /// Parameters: self - value to change; index - zero-based bit index.
    /// Returns: nothing.
    fn set_bit(&mut self, index: usize) {
        if self.limbs.len() <= index / 32 {
            self.limbs.resize(index / 32 + 1, 0);
        }
        self.limbs[index / 32] |= 1 << (index % 32);
    }

    /// Shift the magnitude left while preserving its sign.
    /// Parameters: self - value to shift; bits - nonnegative shift count.
    /// Returns: the exact shifted integer.
    pub(super) fn shl(&self, bits: usize) -> Self {
        if self.is_zero() || bits == 0 {
            return self.clone();
        }
        let word = bits / 32;
        let offset = bits % 32;
        let mut limbs = vec![0; word];
        let mut carry = 0_u64;
        for limb in &self.limbs {
            let value = ((*limb as u64) << offset) | carry;
            limbs.push(value as u32);
            carry = value >> 32;
        }
        if carry != 0 {
            limbs.push(carry as u32);
        }
        Self::from_parts(self.negative, limbs)
    }

    /// Shift the magnitude right while preserving its sign.
    /// Parameters: self - value to shift; bits - nonnegative shift count.
    /// Returns: the truncated shifted integer.
    pub(super) fn shr(&self, bits: usize) -> Self {
        if bits >= self.bit_len() {
            return Self::zero();
        }
        if bits == 0 {
            return self.clone();
        }
        let word = bits / 32;
        let offset = bits % 32;
        let mut limbs = Vec::with_capacity(self.limbs.len() - word);
        for index in word..self.limbs.len() {
            let mut value = (self.limbs[index] as u64) >> offset;
            if offset != 0 && index + 1 < self.limbs.len() {
                value |= (self.limbs[index + 1] as u64) << (32 - offset);
            }
            limbs.push(value as u32);
        }
        Self::from_parts(self.negative, limbs)
    }

    /// Compare two magnitudes without their signs.
    /// Parameters: self - first value; other - second value.
    /// Returns: the magnitude ordering.
    pub(super) fn cmp_abs(&self, other: &Self) -> Ordering {
        self.limbs
            .len()
            .cmp(&other.limbs.len())
            .then_with(|| self.limbs.iter().rev().cmp(other.limbs.iter().rev()))
    }

    /// Add another signed integer.
    /// Parameters: self - first value; other - second value.
    /// Returns: their exact sum.
    fn add(&self, other: &Self) -> Self {
        if self.negative == other.negative {
            return Self::from_parts(self.negative, add_absolute(&self.limbs, &other.limbs));
        }
        match self.cmp_abs(other) {
            Ordering::Greater => {
                Self::from_parts(self.negative, subtract_absolute(&self.limbs, &other.limbs))
            }
            Ordering::Less => {
                Self::from_parts(other.negative, subtract_absolute(&other.limbs, &self.limbs))
            }
            Ordering::Equal => Self::zero(),
        }
    }

    /// Subtract another signed integer.
    /// Parameters: self - minuend; other - subtrahend.
    /// Returns: their exact difference.
    pub(super) fn sub(&self, other: &Self) -> Self {
        let mut negative = other.clone();
        if !negative.is_zero() {
            negative.negative = !negative.negative;
        }
        self.add(&negative)
    }

    /// Multiply by a small nonnegative integer.
    /// Parameters: self - value to multiply; multiplier - small factor.
    /// Returns: the exact product.
    pub(super) fn mul_small(&self, multiplier: u32) -> Self {
        let mut result = self.clone();
        result.mul_add_small(multiplier, 0);
        result
    }

    /// Multiply and add in one limb pass.
    /// Parameters: self - value to change; multiplier - small factor; addend - small sum.
    /// Returns: nothing.
    fn mul_add_small(&mut self, multiplier: u32, addend: u32) {
        let mut carry = u64::from(addend);
        for limb in &mut self.limbs {
            let value = u64::from(*limb) * u64::from(multiplier) + carry;
            *limb = value as u32;
            carry = value >> 32;
        }
        if carry != 0 {
            self.limbs.push(carry as u32);
        }
        let negative = self.negative;
        *self = Self::from_parts(negative, std::mem::take(&mut self.limbs));
    }

    /// Increment a nonnegative value.
    /// Parameters: self - value to increment.
    /// Returns: the exact successor.
    pub(super) fn increment(&self) -> Self {
        debug_assert!(!self.negative);
        let mut result = self.clone();
        result.mul_add_small(1, 1);
        result
    }

    /// Divide magnitudes with quotient and remainder.
    /// Parameters: self - dividend; other - nonzero divisor.
    /// Returns: nonnegative quotient and remainder satisfying dividend = quotient*divisor+remainder.
    pub(super) fn div_rem(&self, other: &Self) -> (Self, Self) {
        debug_assert!(!other.is_zero());
        let mut quotient = Self::zero();
        let mut remainder = Self::zero();
        for index in (0..self.bit_len()).rev() {
            remainder = remainder.shl(1);
            if self.bit(index) {
                remainder.set_bit(0);
            }
            if remainder.cmp_abs(other) != Ordering::Less {
                remainder =
                    Self::from_parts(false, subtract_absolute(&remainder.limbs, &other.limbs));
                quotient.set_bit(index);
            }
        }
        (quotient, remainder)
    }

    /// Read the low 64 magnitude bits.
    /// Parameters: self - value to inspect.
    /// Returns: the low 64 bits, or zero when absent.
    pub(super) fn low_u64(&self) -> u64 {
        u64::from(self.limbs.first().copied().unwrap_or(0))
            | (u64::from(self.limbs.get(1).copied().unwrap_or(0)) << 32)
    }

    /// Check whether the magnitude is odd.
    /// Parameters: self - value to inspect.
    /// Returns: whether the least-significant bit is set.
    pub(super) fn is_odd(&self) -> bool {
        self.limbs.first().is_some_and(|limb| limb & 1 != 0)
    }

    /// Apply a sign to a value.
    /// Parameters: self - value to change; negative - requested sign.
    /// Returns: the signed value, with zero kept canonical.
    pub(super) fn with_negative(&self, negative: bool) -> Self {
        Self::from_parts(negative, self.limbs.clone())
    }

    /// Render canonical signed decimal text.
    /// Parameters: self - value to render.
    /// Returns: decimal text without leading zeros or negative zero.
    pub(super) fn as_string(&self) -> String {
        if self.is_zero() {
            return "0".to_owned();
        }
        let mut value = Self::from_parts(false, self.limbs.clone());
        let mut groups = Vec::new();
        while !value.is_zero() {
            groups.push(value.div_rem_small(1_000_000_000));
        }
        let mut result = groups.pop().expect("nonzero value has a group").to_string();
        for group in groups.iter().rev() {
            result.push_str(&format!("{group:09}"));
        }
        if self.negative {
            result.insert(0, '-');
        }
        trace!("completion::integer::as_string: digits={}", result.len());
        result
    }

    /// Divide in place by a small integer.
    /// Parameters: self - magnitude to divide; divisor - nonzero small divisor.
    /// Returns: the remainder.
    fn div_rem_small(&mut self, divisor: u32) -> u32 {
        debug_assert!(divisor != 0);
        let mut remainder = 0_u64;
        for limb in self.limbs.iter_mut().rev() {
            let current = (remainder << 32) | u64::from(*limb);
            *limb = (current / u64::from(divisor)) as u32;
            remainder = current % u64::from(divisor);
        }
        let negative = self.negative;
        *self = Self::from_parts(negative, std::mem::take(&mut self.limbs));
        remainder as u32
    }
}

/// Add two unsigned limb magnitudes.
/// Parameters: left - first magnitude; right - second magnitude.
/// Returns: their exact sum.
fn add_absolute(left: &[u32], right: &[u32]) -> Vec<u32> {
    let mut result = Vec::with_capacity(left.len().max(right.len()) + 1);
    let mut carry = 0_u64;
    for index in 0..left.len().max(right.len()) {
        let value = u64::from(left.get(index).copied().unwrap_or(0))
            + u64::from(right.get(index).copied().unwrap_or(0))
            + carry;
        result.push(value as u32);
        carry = value >> 32;
    }
    if carry != 0 {
        result.push(carry as u32);
    }
    result
}

/// Subtract a smaller unsigned limb magnitude from a larger one.
/// Parameters: larger - minuend; smaller - subtrahend no greater than larger.
/// Returns: their exact difference.
fn subtract_absolute(larger: &[u32], smaller: &[u32]) -> Vec<u32> {
    let mut result = Vec::with_capacity(larger.len());
    let mut borrow = 0_i64;
    for index in 0..larger.len() {
        let mut value =
            i64::from(larger[index]) - i64::from(smaller.get(index).copied().unwrap_or(0)) - borrow;
        if value < 0 {
            value += 1_i64 << 32;
            borrow = 1;
        } else {
            borrow = 0;
        }
        result.push(value as u32);
    }
    result
}

#[cfg(test)]
mod tests {
    use super::Integer;

    /// Check parsing, signs, arithmetic, shifts, division, and huge formatting.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn preserves_arbitrary_precision_integer_operations() {
        for (text, expected) in [
            ("0", "0"),
            ("-0", "0"),
            ("+000123", "123"),
            ("-000123", "-123"),
            (
                "10000000000000000000000000000000000000000",
                "10000000000000000000000000000000000000000",
            ),
        ] {
            assert_eq!(Integer::parse(text).unwrap().as_string(), expected);
        }
        let done = Integer::parse("-46116860184268890").unwrap();
        let total = Integer::parse("9223372036853777900").unwrap();
        assert_eq!(total.sub(&done).as_string(), "9269488897038046790");
        assert_eq!(done.sub(&total).max_zero().as_string(), "0");
        assert_eq!(done.mul_small(100).as_string(), "-4611686018426889000");
        let value = Integer::parse("123456789012345678901234567890").unwrap();
        assert_eq!(value.shl(137).shr(137), value);
        for (numerator, denominator) in [(0, 1), (1, 3), (100, 7), (123456789, 12345)] {
            let numerator = Integer::from_u64(numerator);
            let denominator = Integer::from_u64(denominator);
            let (quotient, remainder) = numerator.div_rem(&denominator);
            let expected_q = numerator.low_u64() / denominator.low_u64();
            let expected_r = numerator.low_u64() % denominator.low_u64();
            assert_eq!(quotient.low_u64(), expected_q);
            assert_eq!(remainder.low_u64(), expected_r);
        }
        assert!(Integer::parse("1.5").is_err());
        assert!(Integer::parse("").is_err());
    }
}
