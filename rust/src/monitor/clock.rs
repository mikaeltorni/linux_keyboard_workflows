//! Moments as microseconds since 1970, read from the forms programs store.

use crate::notes::instant;
use crate::trace;
use serde::{Deserialize, Deserializer, Serialize, Serializer};

/// A moment in microseconds since 1970 UTC.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct Moment(pub i64);

impl Moment {
    /// Read stored text, taking a time without a timezone as UTC.
    ///
    /// Parameters: text - ISO 8601 text.
    /// Returns: the moment, or nothing for blank or malformed text.
    pub fn parse(text: &str) -> Option<Self> {
        trace!("Moment::parse: text={text}");
        let text = text.trim();
        let read = |text: &str| instant::parse(text).ok().map(|found| Self(found.utc));
        let result = if text.is_empty() {
            None
        } else {
            read(text).or_else(|| read(&format!("{text}+00:00"))).or_else(|| read(&format!("{text}T00:00:00+00:00")))
        };
        trace!("Moment::parse: result={result:?}");
        result
    }

    /// Read the clock.
    ///
    /// Parameters: none.
    /// Returns: the current moment.
    pub fn now() -> Self {
        Self(instant::now())
    }

    /// Measure the time since an earlier moment.
    ///
    /// Parameters: self - later moment; earlier - start.
    /// Returns: seconds, negative when the order is reversed.
    pub fn since(self, earlier: Self) -> f64 {
        (self.0 - earlier.0) as f64 / 1e6
    }
}

impl Serialize for Moment {
    /// Write the moment as UTC text.
    ///
    /// Parameters: self - moment; out - destination.
    /// Returns: the write result.
    fn serialize<S: Serializer>(&self, out: S) -> Result<S::Ok, S::Error> {
        out.serialize_str(&instant::format_utc(self.0))
    }
}

impl<'de> Deserialize<'de> for Moment {
    /// Read the moment from text.
    ///
    /// Parameters: input - serialized text.
    /// Returns: the moment, or why the text is not one.
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        let text = String::deserialize(input)?;
        Self::parse(&text).ok_or_else(|| serde::de::Error::custom(format!("not a time: {text}")))
    }
}
