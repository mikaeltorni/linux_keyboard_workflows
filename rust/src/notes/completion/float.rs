//! Python integer true-division and rounding for project completion.
//!
//! Unlike the overlay's exact decimal-floor owner, this module needs binary
//! shifts and IEEE-754 boundaries. It first rounds the exact rational to f64,
//! then rounds that f64 ties-to-even into an arbitrary-precision integer.

use super::integer::Integer;
use crate::trace;
use std::cmp::Ordering;

/// Native error prefix translated by the Python facade.
pub(super) const OVERFLOW: &str = "overflow:integer division result too large for a float";

/// Compute `round(100 * done / total)` with Python's operation order.
/// Parameters: done - arbitrary-precision done count; total - arbitrary-precision total.
/// Returns: the rounded arbitrary-precision percentage or Python's overflow error.
pub(super) fn percent(done: &Integer, total: &Integer) -> Result<Integer, String> {
    trace!(
        "completion::float::percent: done_bits={} total_bits={}",
        done.bit_len(),
        total.bit_len()
    );
    if total.is_zero() {
        return Ok(Integer::zero());
    }
    let negative = done.is_negative() != total.is_negative();
    let numerator = done.mul_small(100).with_negative(false);
    let denominator = total.with_negative(false);
    let value = ratio_to_float(&numerator, &denominator, negative)?;
    let result = round_float(value);
    trace!(
        "completion::float::percent: result_bits={}",
        result.bit_len()
    );
    Ok(result)
}

/// Return floor(log2(numerator/denominator)) for positive values.
/// Parameters: numerator - positive dividend; denominator - positive divisor.
/// Returns: the normalized binary exponent.
fn normalized_exponent(numerator: &Integer, denominator: &Integer) -> isize {
    let mut exponent = numerator.bit_len() as isize - denominator.bit_len() as isize;
    if exponent >= 0 {
        if numerator.cmp_abs(&denominator.shl(exponent as usize)) == Ordering::Less {
            exponent -= 1;
        }
    } else if numerator.shl((-exponent) as usize).cmp_abs(denominator) == Ordering::Less {
        exponent -= 1;
    }
    exponent
}

/// Round a positively scaled rational to an integer, ties-to-even.
/// Parameters: numerator - positive dividend; denominator - positive divisor; scale - binary scale.
/// Returns: the rounded scaled quotient.
fn rounded_scaled(numerator: &Integer, denominator: &Integer, scale: isize) -> Integer {
    let (scaled_numerator, scaled_denominator) = if scale >= 0 {
        (numerator.shl(scale as usize), denominator.clone())
    } else {
        (numerator.clone(), denominator.shl((-scale) as usize))
    };
    let (quotient, remainder) = scaled_numerator.div_rem(&scaled_denominator);
    match remainder.shl(1).cmp_abs(&scaled_denominator) {
        Ordering::Greater => quotient.increment(),
        Ordering::Equal if quotient.is_odd() => quotient.increment(),
        _ => quotient,
    }
}

/// Convert an exact rational to the f64 produced by Python integer true division.
/// Parameters: numerator - nonnegative dividend; denominator - positive divisor;
/// negative - requested result sign.
/// Returns: the correctly rounded finite f64 or Python's overflow error.
fn ratio_to_float(
    numerator: &Integer,
    denominator: &Integer,
    negative: bool,
) -> Result<f64, String> {
    let sign = if negative { 1_u64 << 63 } else { 0 };
    if numerator.is_zero() {
        return Ok(f64::from_bits(sign));
    }
    let mut exponent = normalized_exponent(numerator, denominator);
    if exponent >= -1022 {
        let mut quotient = rounded_scaled(numerator, denominator, 52 - exponent);
        if quotient.bit_len() > 53 {
            quotient = quotient.shr(1);
            exponent += 1;
        }
        if exponent > 1023 {
            return Err(OVERFLOW.to_owned());
        }
        let fraction = quotient.low_u64() - (1_u64 << 52);
        let bits = sign | (((exponent + 1023) as u64) << 52) | fraction;
        Ok(f64::from_bits(bits))
    } else {
        let quotient = rounded_scaled(numerator, denominator, 1074);
        Ok(f64::from_bits(sign | quotient.low_u64()))
    }
}

/// Round a finite f64 ties-to-even into an arbitrary-precision integer.
/// Parameters: value - finite f64 input.
/// Returns: the exact rounded integer without narrowing its magnitude.
fn round_float(value: f64) -> Integer {
    let bits = value.to_bits();
    let negative = bits >> 63 != 0;
    let exponent = ((bits >> 52) & 0x7ff) as isize;
    let fraction = bits & ((1_u64 << 52) - 1);
    if exponent == 0 {
        return Integer::zero();
    }
    let integer = Integer::from_u64((1_u64 << 52) | fraction);
    let shift = exponent - 1023 - 52;
    let result = if shift >= 0 {
        integer.shl(shift as usize)
    } else {
        let right = (-shift) as usize;
        let quotient = integer.shr(right);
        let remainder = integer.sub(&quotient.shl(right));
        let halfway = Integer::from_u64(1).shl(right - 1);
        match remainder.cmp_abs(&halfway) {
            Ordering::Greater => quotient.increment(),
            Ordering::Equal if quotient.is_odd() => quotient.increment(),
            _ => quotient,
        }
    };
    result.with_negative(negative)
}

#[cfg(test)]
mod tests {
    use super::super::integer::Integer;
    use super::{percent, ratio_to_float, round_float, OVERFLOW};

    /// Check Python operation order, signs, huge values, and float boundaries.
    /// Parameters: none.
    /// Returns: none; assertions stop on a mismatch.
    #[test]
    fn matches_python_true_division_and_rounding() {
        for (done, total, expected) in [
            ("0", "0", "0"),
            ("1", "3", "33"),
            ("2", "3", "67"),
            ("1", "8", "12"),
            ("3", "8", "38"),
            ("2", "1", "200"),
            ("-1", "3", "-33"),
            ("1", "-3", "-33"),
            ("-1", "-3", "33"),
            ("46116860184268890", "9223372036853777900", "0"),
            ("9223372036854775808", "1", "922337203685477580800"),
            (
                "10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
                "10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000",
                "100",
            ),
            ("1", "10000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000", "0"),
        ] {
            let result = percent(&Integer::parse(done).unwrap(), &Integer::parse(total).unwrap())
                .unwrap();
            assert_eq!(result.as_string(), expected, "done={done} total={total}");
        }
        assert_eq!(
            ratio_to_float(&Integer::from_u64(1), &Integer::from_u64(10), false)
                .unwrap()
                .to_bits(),
            0.1_f64.to_bits()
        );
        assert_eq!(round_float(0.5).as_string(), "0");
        assert_eq!(round_float(1.5).as_string(), "2");
        assert_eq!(round_float(2.5).as_string(), "2");
        assert_eq!(round_float(-1.5).as_string(), "-2");
        assert_eq!(round_float(f64::from_bits(1)).as_string(), "0");
        let huge = Integer::parse(&"1".repeat(401)).unwrap();
        assert_eq!(percent(&huge, &Integer::from_u64(1)).unwrap_err(), OVERFLOW);
    }
}
