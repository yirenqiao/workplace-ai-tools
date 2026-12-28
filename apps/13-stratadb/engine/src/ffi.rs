//! 给 Python（ctypes）用的 C 接口。全工程只有这个模块使用 `unsafe`，并且只做三件事：
//! 把指针 + 长度变成切片、把结果交出去、把它收回来释放。
//!
//! 约定：每个函数返回 0（成功）、1（没有这个键）或 -1（出错）；`out` 得到一个 `Buf`，用完必须 `sdb_free`。
//! 出错时 `out` 里是 `错误代码\n说明`（UTF-8）。panic 在这里截住，变成错误，不会穿过边界。
#![allow(unsafe_code)]

use crate::engine::{Db, Options, SyncPolicy, WriteBatch};
use crate::i18n::{self, Error, Lang};
use crate::vector::{self, VectorIndex};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::Path;
use std::sync::{Mutex, MutexGuard};

/// 以这个前缀开头的键，值是一个向量（小端 f32）；它们同时放在内存里供检索。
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

/// SAFETY：调用方保证 `ptr` 指向 `len` 个可读字节（Python 的 bytes 对象，在调用期间不会被释放）。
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
    // SAFETY：`out` 是调用方在栈上准备好的 Buf
    unsafe { out.write(buf) };
}

fn run(out: *mut Buf, f: impl FnOnce() -> Answer) -> i32 {
    let (code, bytes) = match catch_unwind(AssertUnwindSafe(f)) {
        Ok(Ok(x)) => x,
        Ok(Err(e)) => (-1, format!("{}\n{}", e.code, e.localized(Lang::En)).into_bytes()),
        Err(_) => (-1, b"panic\nthe engine stopped unexpectedly".to_vec()),
    };
    give(out, bytes);
    code
}

fn bad(detail: &str) -> Error {
    Error::invalid("err.internal", vec![("detail", detail.to_string())])
}

/// 取回 `give` 交出去的内存。
#[no_mangle]
pub extern "C" fn sdb_free(buf: Buf) {
    if !buf.ptr.is_null() {
        // SAFETY：指针和长度原样来自 `give`，并且每个 Buf 只释放一次
        unsafe { drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(buf.ptr, buf.len))) };
    }
}

/// 打开数据目录。`sync`：1 = 每次写入都落盘（默认），0 = 由系统决定（只给测试用）。
#[no_mangle]
pub extern "C" fn sdb_open(path: *const u8, len: usize, sync: i32, handle: *mut *mut Handle, out: *mut Buf) -> i32 {
    run(out, || {
        i18n::set_lang(Lang::En);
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
        // SAFETY：`handle` 是调用方准备好的一个指针变量
        unsafe { handle.write(Box::into_raw(h)) };
        Ok((0, Vec::new()))
    })
}

/// 关闭。之后不能再使用这个句柄（Python 一侧用锁保证）。
#[no_mangle]
pub extern "C" fn sdb_close(h: *mut Handle, out: *mut Buf) -> i32 {
    run(out, || {
        if h.is_null() {
            return Ok((0, Vec::new()));
        }
        // SAFETY：来自 `sdb_open` 的 Box，只收回一次
        let h = unsafe { Box::from_raw(h) };
        h.db.close()?;
        Ok((0, Vec::new()))
    })
}

fn with(h: *const Handle, out: *mut Buf, f: impl FnOnce(&Handle) -> Answer) -> i32 {
    run(out, || {
        // SAFETY：非空的句柄来自 `sdb_open`，并且还没有关闭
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

/// 一次写入多个键：要么全部生效，要么全部不生效（一个批次是 WAL 里的一条记录）。
/// 每项 = 类型 u8（1 写入，0 删除）| 键长 u32 | 键 |（写入时）过期时间 u64（Unix 毫秒，0 = 不过期）| 值长 u32 | 值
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

/// 以 `prefix` 开头的键，按键的顺序，最多 `limit` 个（0 = 全部）。结果 = （键长 | 键 | 值长 | 值）…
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

/// 离 `query`（小端 f32）最近的 `k` 个向量。结果 = （键长 | 键 | 相似度 f32）…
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

/// 大小和内部状态，JSON。
#[no_mangle]
pub extern "C" fn sdb_stats(h: *const Handle, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let (r, bytes) = (h.db.recovery_info(), crate::engine::db::dir_size(h.db.dir()));
        Ok((0, format!("{{\"version\":\"{}\",\"bytes\":{},\"vectors\":{},\"recovered\":{}}}", crate::VERSION, bytes, index(h).len(), r.wal_records).into_bytes()))
    })
}

/// 刷盘后核对每一个数据块的校验和，JSON。
#[no_mangle]
pub extern "C" fn sdb_verify(h: *const Handle, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        h.db.flush()?;
        let r = h.db.verify_live();
        Ok((0, format!("{{\"ok\":{},\"files\":{},\"blocks\":{},\"entries\":{},\"bytes\":{}}}", r.ok(), r.tables, r.blocks, r.entries, r.bytes).into_bytes()))
    })
}

/// 使用中也能做的一致备份；目标文件夹必须不存在或为空。
#[no_mangle]
pub extern "C" fn sdb_backup(h: *const Handle, dest: *const u8, len: usize, out: *mut Buf) -> i32 {
    with(h, out, |h| {
        let dest = std::str::from_utf8(unsafe { slice(dest, len) }).map_err(|_| bad("the path is not UTF-8"))?;
        let r = h.db.backup(Path::new(dest))?;
        Ok((0, format!("{{\"files\":{},\"bytes\":{},\"entries\":{}}}", r.files, r.bytes, r.entries).into_bytes()))
    })
}
