//! The C interface for Python (ctypes). This is the only module that uses `unsafe`, and it does just three things with it:
//! turn a pointer and a length into a slice, hand a result out, and take it back to free it.
//!
//! Convention: every function returns 0 (done), 1 (no such key) or -1 (failed); `out` receives a `Buf` that must be given to `sdb_free`.
//! After a failure `out` holds `error code\nexplanation` (UTF-8). A panic is caught here and becomes an error; it never crosses the border.
#![allow(unsafe_code)]

use crate::engine::{Db, Options, SyncPolicy, WriteBatch};
use crate::error::Error;
use crate::vector::{self, VectorIndex};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::Path;
use std::sync::{Mutex, MutexGuard};

/// The value of a key that begins with this prefix is a vector (little-endian f32); these are also kept in memory for the search.
const VECTOR_PREFIX: &[u8] = b"v:";

pub struct Handle {
    db: Db,
    vectors: Mutex<VectorIndex>,
}

#[repr(C)]
pub struct Buf {
    pub ptr: *mut u8,
    pub len: usize,
}

type Answer = Result<(i32, Vec<u8>), Error>;

fn index(h: &Handle) -> MutexGuard<'_, VectorIndex> {
    h.vectors.lock().unwrap_or_else(|e| e.into_inner())
}

/// SAFETY: the caller guarantees that `ptr` points to `len` readable bytes (a Python bytes object, which is not freed during the call).
unsafe fn slice<'a>(ptr: *const u8, len: usize) -> &'a [u8] {
    if ptr.is_null() || len == 0 {
        &[]
    } else {
        std::slice::from_raw_parts(ptr, len)
    }
}

fn give(out: *mut Buf, bytes: Vec<u8>) {
    let mut b = bytes.into_boxed_slice();
    let buf = Buf { ptr: b.as_mut_ptr(), len: b.len() };
    std::mem::forget(b);
    // SAFETY: `out` is a Buf that the caller has prepared on its stack
    unsafe { out.write(buf) };
}

fn run(out: *mut Buf, f: impl FnOnce() -> Answer) -> i32 {
    let (code, bytes) = match catch_unwind(AssertUnwindSafe(f)) {
        Ok(Ok(x)) => x,
        Ok(Err(e)) => (-1, format!("{}\n{}", e.code, e).into_bytes()),
        Err(_) => (-1, b"panic\nthe engine stopped unexpectedly".to_vec()),
    };
    give(out, bytes);
    code
}

fn bad(detail: &str) -> Error {
    Error::invalid("err.internal", vec![("detail", detail.to_string())])
}

/// Takes back the memory that `give` has handed out.
#[no_mangle]
pub extern "C" fn sdb_free(buf: Buf) {
    if !buf.ptr.is_null() {
        // SAFETY: pointer and length come unchanged from `give`, and every Buf is freed only once
        unsafe { drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(buf.ptr, buf.len))) };
    }
}

/// Opens a data directory. `sync`: 1 = every write reaches the disk (the default), 0 = the system decides (for tests only).
#[no_mangle]
pub extern "C" fn sdb_open(path: *const u8, len: usize, sync: i32, handle: *mut *mut Handle, out: *mut Buf) -> i32 {
    run(out, || {
        let path = std::str::from_utf8(unsafe { slice(path, len) }).map_err(|_| bad("the path is not UTF-8"))?;
        let opts = Options { sync: if sync == 0 { SyncPolicy::Never } else { SyncPolicy::Always }, memtable_size: 4 << 20, block_cache_bytes: 16 << 20, ..Default::default() };
        let db = Db::open(Path::new(path), opts)?;
        let mut ix = VectorIndex::default();
        let mut it = db.iter(VECTOR_PREFIX, Some(b"v;"));
        while let Some((key, value, _)) = it.next()? {
            if let Some(v) = vector::decode(&value) {
                ix.put(&key, &v);
            }
        }
        drop(it);
        let h = Box::new(Handle { db, vectors: Mutex::new(ix) });
        // SAFETY: `handle` is a pointer variable that the caller has prepared
        unsafe { handle.write(Box::into_raw(h)) };
        Ok((0, Vec::new()))
    })
}

/// Closes it. The handle must not be used afterwards (the Python side makes sure of that with a lock).
#[no_mangle]
pub extern "C" fn sdb_close(h: *mut Handle, out: *mut Buf) -> i32 {
    run(out, || {
        if h.is_null() {
            return Ok((0, Vec::new()));
        }
        // SAFETY: this Box comes from `sdb_open` and is taken back only once
        let h = unsafe { Box::from_raw(h) };
        h.db.close()?;
        Ok((0, Vec::new()))
    })
}

fn with(h: *const Handle, out: *mut Buf, f: impl FnOnce(&Handle) -> Answer) -> i32 {
    run(out, || {
        // SAFETY: a handle that is not null comes from `sdb_open` and has not been closed yet
        let h = unsafe { h.as_ref() }.ok_or_else(|| bad("the store is closed"))?;
        f(h)
    })
}

#[no_mangle]
pub extern "C" fn sdb_get(h: *const Handle, key: *const u8, len: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| Ok(h.db.get(unsafe { slice(key, len) })?.map_or((1, Vec::new()), |v| (0, v))))
}

struct Cursor<'a>(&'a [u8]);

impl<'a> Cursor<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8], Error> {
        if n > self.0.len() {
            return Err(bad("a batch is cut off"));
        }
        let (a, b) = self.0.split_at(n);
        self.0 = b;
        Ok(a)
    }

    fn chunk(&mut self) -> Result<&'a [u8], Error> {
        let n = self.take(4)?;
        self.take(u32::from_le_bytes([n[0], n[1], n[2], n[3]]) as usize)
    }
}

/// Writes several keys at once: either all of them count or none (a batch is one record in the WAL).
/// Each item = kind u8 (1 write, 0 delete) | key length u32 | key | (for a write) expiry u64 (Unix ms, 0 = never) | value length u32 | value
#[no_mangle]
pub extern "C" fn sdb_batch(h: *const Handle, ops: *const u8, len: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let mut c = Cursor(unsafe { slice(ops, len) });
        let mut batch = WriteBatch::new();
        let mut vectors: Vec<(&[u8], Option<Vec<f32>>)> = Vec::new();
        while !c.0.is_empty() {
            let kind = c.take(1)?[0];
            let key = c.chunk()?;
            match kind {
                1 => {
                    let t = c.take(8)?;
                    let expire = u64::from_le_bytes([t[0], t[1], t[2], t[3], t[4], t[5], t[6], t[7]]);
                    let value = c.chunk()?;
                    if key.starts_with(VECTOR_PREFIX) {
                        vectors.push((key, Some(vector::decode(value).ok_or_else(|| bad("this is not a vector"))?)));
                    }
                    batch.put(key, value, expire);
                }
                0 => {
                    if key.starts_with(VECTOR_PREFIX) {
                        vectors.push((key, None));
                    }
                    batch.delete(key);
                }
                _ => return Err(bad("unknown kind of operation")),
            }
        }
        if !batch.is_empty() {
            h.db.write(batch)?;
        }
        let mut ix = index(h);
        for (key, v) in vectors {
            match v {
                Some(v) => {
                    ix.put(key, &v);
                }
                None => ix.remove(key),
            }
        }
        Ok((0, Vec::new()))
    })
}

fn push(out: &mut Vec<u8>, b: &[u8]) {
    out.extend_from_slice(&(b.len() as u32).to_le_bytes());
    out.extend_from_slice(b);
}

/// The keys that begin with `prefix`, in key order, at most `limit` (0 = all). Result = (key length | key | value length | value)...
#[no_mangle]
pub extern "C" fn sdb_scan(h: *const Handle, prefix: *const u8, len: usize, limit: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let prefix = unsafe { slice(prefix, len) };
        let end = crate::engine::format::prefix_end(prefix);
        let mut it = h.db.iter(prefix, end.as_deref());
        let (mut res, mut n) = (Vec::new(), 0);
        while limit == 0 || n < limit {
            let Some((key, value, _)) = it.next()? else { break };
            push(&mut res, &key);
            push(&mut res, &value);
            n += 1;
        }
        Ok((0, res))
    })
}

/// The `k` vectors nearest to `query` (little-endian f32). Result = (key length | key | similarity f32)...
#[no_mangle]
pub extern "C" fn sdb_nearest(h: *const Handle, prefix: *const u8, len: usize, query: *const u8, qlen: usize, k: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let q = vector::decode(unsafe { slice(query, qlen) }).ok_or_else(|| bad("this is not a vector"))?;
        let mut res = Vec::new();
        for (key, score) in index(h).nearest(unsafe { slice(prefix, len) }, &q, k) {
            push(&mut res, key);
            res.extend_from_slice(&score.to_le_bytes());
        }
        Ok((0, res))
    })
}

/// Size and inner state, as JSON.
#[no_mangle]
pub extern "C" fn sdb_stats(h: *const Handle, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let (r, bytes) = (h.db.recovery_info(), crate::engine::db::dir_size(h.db.dir()));
        Ok((0, format!("{{\"version\":\"{}\",\"bytes\":{},\"vectors\":{},\"recovered\":{}}}", crate::VERSION, bytes, index(h).len(), r.wal_records).into_bytes()))
    })
}

/// Flushes, then checks the checksum of every data block; JSON.
#[no_mangle]
pub extern "C" fn sdb_verify(h: *const Handle, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        h.db.flush()?;
        let r = h.db.verify_live();
        Ok((0, format!("{{\"ok\":{},\"files\":{},\"blocks\":{},\"entries\":{},\"bytes\":{}}}", r.ok(), r.tables, r.blocks, r.entries, r.bytes).into_bytes()))
    })
}

/// A consistent backup that can be made during use; the target folder must not exist or must be empty.
#[no_mangle]
pub extern "C" fn sdb_backup(h: *const Handle, dest: *const u8, len: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let dest = std::str::from_utf8(unsafe { slice(dest, len) }).map_err(|_| bad("the path is not UTF-8"))?;
        let r = h.db.backup(Path::new(dest))?;
        Ok((0, format!("{{\"files\":{},\"bytes\":{},\"entries\":{}}}", r.files, r.bytes, r.entries).into_bytes()))
    })
}
