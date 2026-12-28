//! Encoding of internal keys and values.
//!
//! Internal key = user key ++ 8 bytes. These 8 bytes are `!((seq << 8) | kind)` in big-endian order,
//! so the versions of one user key are sorted by sequence number **from new to old**.
//! Value = varint(expiry, Unix ms, 0 = never) ++ raw bytes; the value of a tombstone is empty.

use crate::util::codec::{get_varint, put_varint};
use std::cmp::Ordering;

pub const KIND_DEL: u8 = 0;
pub const KIND_PUT: u8 = 1;
/// A sequence number has 56 bits.
pub const MAX_SEQ: u64 = (1 << 56) - 1;
pub const TRAILER: usize = 8;

/// The longest key allowed (bytes).
pub const MAX_KEY_LEN: usize = 64 * 1024;

#[inline]
pub fn pack(seq: u64, kind: u8) -> u64 {
    (seq << 8) | kind as u64
}

pub fn make_ikey(user: &[u8], seq: u64, kind: u8) -> Vec<u8> {
    let mut v = Vec::with_capacity(user.len() + TRAILER);
    v.extend_from_slice(user);
    v.extend_from_slice(&(!pack(seq, kind)).to_be_bytes());
    v
}

/// The internal key for a lookup: it sorts before every version of this user key with a seq <= the given one.
pub fn seek_ikey(user: &[u8], seq: u64) -> Vec<u8> {
    make_ikey(user, seq, 0xff)
}

#[inline]
pub fn user_key(ikey: &[u8]) -> &[u8] {
    &ikey[..ikey.len() - TRAILER]
}

/// Splits into (user key, sequence number, kind). The caller guarantees a length >= 8.
#[inline]
pub fn split_ikey(ikey: &[u8]) -> (&[u8], u64, u8) {
    let n = ikey.len() - TRAILER;
    let mut t = [0u8; 8];
    t.copy_from_slice(&ikey[n..]);
    let packed = !u64::from_be_bytes(t);
    (&ikey[..n], packed >> 8, packed as u8)
}

/// Compares internal keys: first the user key, then the last 8 bytes (a newer version comes first).
#[inline]
pub fn cmp_ikey(a: &[u8], b: &[u8]) -> Ordering {
    let (ua, ta) = a.split_at(a.len() - TRAILER);
    let (ub, tb) = b.split_at(b.len() - TRAILER);
    ua.cmp(ub).then_with(|| ta.cmp(tb))
}

pub fn encode_value(expire: u64, value: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(value.len() + 10);
    put_varint(&mut v, expire);
    v.extend_from_slice(value);
    v
}

/// Decodes into (expiry, raw value).
pub fn decode_value(enc: &[u8]) -> Option<(u64, &[u8])> {
    let (exp, n) = get_varint(enc)?;
    Some((exp, &enc[n..]))
}

/// The smallest key that is greater than every key beginning with `prefix`; none when all bytes are 0xff.
pub fn prefix_end(prefix: &[u8]) -> Option<Vec<u8>> {
    let mut v = prefix.to_vec();
    while let Some(last) = v.pop() {
        if last != 0xff {
            v.push(last + 1);
            return Some(v);
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ordering() {
        let a5 = make_ikey(b"a", 5, KIND_PUT);
        let a9 = make_ikey(b"a", 9, KIND_PUT);
        let ab = make_ikey(b"ab", 1, KIND_PUT);
        let b1 = make_ikey(b"b", 1, KIND_DEL);
        assert_eq!(cmp_ikey(&a9, &a5), Ordering::Less); // the newer version comes first
        assert_eq!(cmp_ikey(&a5, &ab), Ordering::Less); // "a" < "ab", whatever the last 8 bytes are
        assert_eq!(cmp_ikey(&ab, &b1), Ordering::Less);
        assert_eq!(split_ikey(&a9), (&b"a"[..], 9, KIND_PUT));
        assert_eq!(split_ikey(&b1), (&b"b"[..], 1, KIND_DEL));
        // the lookup key sorts before the record with the same sequence number and after any higher one
        let s = seek_ikey(b"a", 7);
        assert_eq!(cmp_ikey(&a9, &s), Ordering::Less);
        assert_eq!(cmp_ikey(&s, &a5), Ordering::Less);
        let s5 = seek_ikey(b"a", 5);
        assert_ne!(cmp_ikey(&s5, &a5), Ordering::Greater);
        // the order must also hold when a user key contains 0xff
        let x = make_ikey(b"a\xff", 1, KIND_PUT);
        assert_eq!(cmp_ikey(&a5, &x), Ordering::Less);
        assert_eq!(split_ikey(&make_ikey(b"", MAX_SEQ, KIND_PUT)), (&b""[..], MAX_SEQ, KIND_PUT));
    }

    #[test]
    fn values_and_prefix() {
        let e = encode_value(1234567890123, b"hello");
        assert_eq!(decode_value(&e), Some((1234567890123, &b"hello"[..])));
        assert_eq!(decode_value(&encode_value(0, b"")), Some((0, &b""[..])));
        assert_eq!(decode_value(&[]), None);
        assert_eq!(prefix_end(b"abc"), Some(b"abd".to_vec()));
        assert_eq!(prefix_end(b"a\xff\xff"), Some(b"b".to_vec()));
        assert_eq!(prefix_end(b"\xff\xff"), None);
        assert_eq!(prefix_end(b""), None);
    }
}
