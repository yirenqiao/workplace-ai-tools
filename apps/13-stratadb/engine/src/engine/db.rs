//! The database itself: opening and recovery, the write path, the read path, snapshots, transactional updates.

use super::batch::{Op, WriteBatch};
use super::cache::BlockCache;
use super::env::{self, Faults};
use super::format::{decode_value, encode_value, seek_ikey, split_ikey, KIND_DEL, KIND_PUT, MAX_KEY_LEN, MAX_SEQ};
use super::iter::{InternalIter, LevelIter, MemIter, MergingIter};
use super::logfile::{read_log, TailMode};
use super::memtable::{Found, MemTable};
use super::sstable::TableIter;
use super::version::{self, FileDesc, FileMeta, Manifest, Version, VersionEdit, NUM_LEVELS};
use super::wal::{wal_name, Wal, WAL_MAGIC};
use crate::error::{Error, Result};
use std::collections::BTreeMap;
use std::fs::File;
use std::ops::Bound;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, RwLock};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

/// When the WAL reaches the disk.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SyncPolicy {
    /// fsync before every write returns (concurrent writes share one fsync).
    Always,
    /// fsync in the background every N milliseconds.
    Interval(u64),
    /// Never call fsync; the operating system decides.
    Never,
}

/// Callback of a scan: (key, value, expiry) -> whether to go on.
pub type ScanFn<'a> = dyn FnMut(&[u8], &[u8], u64) -> bool + 'a;
/// One item of an iterator: (key, value, expiry).
pub type Item = (Vec<u8>, Vec<u8>, u64);
pub type ClockFn = Arc<dyn Fn() -> u64 + Send + Sync>;
pub type EventFn = Arc<dyn Fn(&str, &Error) + Send + Sync>;

#[derive(Clone)]
pub struct Options {
    /// Size at which the memtable is frozen and flushed.
    pub memtable_size: usize,
    pub block_size: usize,
    pub block_cache_bytes: usize,
    pub sync: SyncPolicy,
    /// Target size of one output file of a compaction.
    pub target_file_size: u64,
    /// Capacity of L1; every further level is `level_multiplier` times as large.
    pub level_base_bytes: u64,
    pub level_multiplier: u64,
    /// Number of L0 files that starts a compaction.
    pub l0_compaction_trigger: usize,
    /// Number of L0 files at which writes wait for the compaction.
    pub l0_stall_trigger: usize,
    pub bloom_bits_per_key: usize,
    /// Whether to start the background compaction thread (tests switch it off and compact by hand).
    pub background_compaction: bool,
    /// Salvage mode: damage in the middle of the WAL does not stop the opening; everything before the damage is kept.
    pub salvage_wal: bool,
    /// A manifest larger than this is rewritten as one snapshot (otherwise it would grow for ever).
    pub manifest_rotate_bytes: u64,
    /// The clock (Unix ms). None means the system clock; tests can put in their own.
    pub clock: Option<ClockFn>,
    /// Fault injection (for tests).
    pub faults: Option<Arc<Faults>>,
    /// Called when a background task fails (arguments: name of the task, error).
    pub on_bg_error: Option<EventFn>,
}

impl Default for Options {
    fn default() -> Self {
        Options {
            memtable_size: 16 << 20,
            block_size: 4096,
            block_cache_bytes: 64 << 20,
            sync: SyncPolicy::Always,
            target_file_size: 16 << 20,
            level_base_bytes: 64 << 20,
            level_multiplier: 10,
            l0_compaction_trigger: 4,
            l0_stall_trigger: 20,
            bloom_bits_per_key: 10,
            background_compaction: true,
            salvage_wal: false,
            manifest_rotate_bytes: 4 << 20,
            clock: None,
            faults: None,
            on_bg_error: None,
        }
    }
}

/// The content of a live key.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Entry {
    pub value: Vec<u8>,
    /// Time of expiry (Unix ms); 0 means never.
    pub expire: u64,
}

/// The consistent view of a reader: two memtables and one version of the files. As long as a reader holds it, its files are not deleted.
pub struct SuperVersion {
    pub mem: Arc<MemTable>,
    pub imm: Option<Arc<MemTable>>,
    pub version: Arc<Version>,
}

pub(crate) struct State {
    pub version: Arc<Version>,
    pub manifest: Manifest,
    pub imm: Option<Arc<MemTable>>,
    /// The number of the WAL that belongs to the active memtable.
    pub mem_wal_number: u64,
    /// Goes up by one with every FLUSHDB: a flush or compaction that notices the change throws its result away.
    pub epoch: u64,
    pub flush_error: Option<Error>,
    pub compaction_error: Option<Error>,
    /// Per level, the key after which the next compaction picks its file (round robin).
    pub compact_pointer: Vec<Vec<u8>>,
    /// The log_number and last_seq that the manifest holds now (a rewritten manifest has to carry them over unchanged).
    pub log_number: u64,
    pub flushed_seq: u64,
}

pub(crate) struct WriteState {
    pub mem: Arc<MemTable>,
    pub wal: Arc<Wal>,
}

#[derive(Default)]
pub(crate) struct Counters {
    pub flushes: AtomicU64,
    pub flush_bytes: AtomicU64,
    pub compactions: AtomicU64,
    pub trivial_moves: AtomicU64,
    pub compaction_bytes_in: AtomicU64,
    pub compaction_bytes_out: AtomicU64,
    pub compaction_dropped: AtomicU64,
    pub compaction_last_ms: AtomicU64,
    pub compaction_total_ms: AtomicU64,
    pub compaction_running: AtomicBool,
    pub stalls: AtomicU64,
    pub stall_ms: AtomicU64,
    pub wal_bytes: AtomicU64,
    pub writes: AtomicU64,
    pub bloom_skips: AtomicU64,
}

/// What the recovery did when the database was opened.
#[derive(Clone, Debug, Default)]
pub struct RecoveryInfo {
    pub wal_files: u64,
    pub wal_records: u64,
    pub wal_ops: u64,
    /// Number of bytes dropped at the end (a half-written record).
    pub wal_dropped_bytes: u64,
    /// Whether salvage mode skipped damaged content.
    pub salvaged: bool,
    pub tables: u64,
    pub duration_ms: u64,
    pub fresh: bool,
}

pub(crate) struct DbInner {
    pub dir: PathBuf,
    pub opts: Options,
    _lock: File,
    pub cache: Arc<BlockCache>,
    pub write: Mutex<WriteState>,
    pub state: Mutex<State>,
    pub cond: Condvar,
    pub sv: RwLock<Arc<SuperVersion>>,
    pub visible_seq: AtomicU64,
    pub next_file: AtomicU64,
    clock_hw: AtomicU64,
    current_wal: Mutex<Arc<Wal>>,
    pub shutdown: AtomicBool,
    fatal: Mutex<Option<Error>>,
    pub compaction_lock: Mutex<()>,
    pub counters: Counters,
    pub recovery: RecoveryInfo,
}

pub struct Db {
    pub(crate) inner: Arc<DbInner>,
    threads: Mutex<Vec<JoinHandle<()>>>,
}

pub(crate) fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

#[derive(Clone, Debug, Default)]
pub struct LevelStats {
    pub level: usize,
    pub files: usize,
    pub bytes: u64,
    pub entries: u64,
    pub target_bytes: u64,
}

#[derive(Clone, Debug, Default)]
pub struct DbStats {
    pub levels: Vec<LevelStats>,
    pub sst_files: usize,
    pub sst_bytes: u64,
    pub sst_entries: u64,
    pub memtable_bytes: usize,
    pub memtable_entries: usize,
    pub imm_bytes: usize,
    pub wal_bytes: u64,
    pub index_filter_bytes: usize,
    pub cache_used: usize,
    pub cache_capacity: usize,
    pub cache_hits: u64,
    pub cache_misses: u64,
    pub cache_evictions: u64,
    pub last_seq: u64,
    pub flushes: u64,
    pub flush_bytes: u64,
    pub compactions: u64,
    pub trivial_moves: u64,
    pub compaction_bytes_in: u64,
    pub compaction_bytes_out: u64,
    pub compaction_dropped: u64,
    pub compaction_last_ms: u64,
    pub compaction_total_ms: u64,
    pub compaction_running: bool,
    pub stalls: u64,
    pub stall_ms: u64,
    pub wal_written_bytes: u64,
    pub writes: u64,
    pub disk_bytes: u64,
    pub flush_error: Option<Error>,
    pub compaction_error: Option<Error>,
    pub fatal_error: Option<Error>,
    /// Estimated number of keys (the records of all files and memtables, old versions and tombstones included).
    pub approx_keys: u64,
}

/// The size of all ordinary files in the directory.
pub fn dir_size(dir: &Path) -> u64 {
    std::fs::read_dir(dir).map(|rd| rd.flatten().filter_map(|e| e.metadata().ok()).filter(|m| m.is_file()).map(|m| m.len()).sum()).unwrap_or(0)
}

/// Reads a file name of the data directory.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum FileKind {
    Sst(u64),
    Wal(u64),
    Manifest(u64),
    Temp,
    Other,
}

pub(crate) fn classify(name: &str) -> FileKind {
    // a number has at least 6 digits (padded with zeros) and simply gets longer after 999999
    let num = |s: &str| if (6..=19).contains(&s.len()) && s.bytes().all(|b| b.is_ascii_digit()) { s.parse::<u64>().ok() } else { None };
    if let Some(n) = name.strip_suffix(".sst").and_then(num) {
        FileKind::Sst(n)
    } else if let Some(n) = name.strip_suffix(".wal").and_then(num) {
        FileKind::Wal(n)
    } else if let Some(n) = name.strip_prefix("MANIFEST-").and_then(num) {
        FileKind::Manifest(n)
    } else if name.ends_with(".tmp") {
        FileKind::Temp
    } else {
        FileKind::Other
    }
}

pub(crate) fn list_dir(dir: &Path) -> Result<Vec<String>> {
    let mut names = Vec::new();
    for e in std::fs::read_dir(dir).map_err(|e| Error::io(dir.display(), e))? {
        let e = e.map_err(|e| Error::io(dir.display(), e))?;
        names.push(e.file_name().to_string_lossy().to_string());
    }
    names.sort();
    Ok(names)
}

/// Opens the lock file of the data directory and locks it; the error is `locked` when another process holds it.
pub(crate) fn acquire_lock(dir: &Path) -> Result<File> {
    let p = dir.join("LOCK");
    let f = env::open_private(&p).map_err(|e| Error::io(p.display(), e))?;
    match f.try_lock() {
        Ok(()) => Ok(f),
        Err(std::fs::TryLockError::WouldBlock) => Err(Error::new("locked", "err.locked", vec![("dir", dir.display().to_string())])),
        Err(std::fs::TryLockError::Error(e)) => Err(Error::io(p.display(), e)),
    }
}

impl DbInner {
    /// The current time, which never goes back (Unix ms). When the system clock is set back, it stays at its highest value until the real time catches up.
    pub fn now(&self) -> u64 {
        let t = match &self.opts.clock {
            Some(c) => c(),
            None => crate::util::system_now_ms(),
        };
        self.clock_hw.fetch_max(t, Ordering::AcqRel).max(t)
    }

    pub fn fatal_error(&self) -> Option<Error> {
        lock(&self.fatal).clone()
    }

    fn set_fatal(&self, e: &Error) {
        let mut f = lock(&self.fatal);
        if f.is_none() {
            *f = Some(Error::new("readonly", "err.fatal", vec![("detail", e.to_string())]));
        }
    }

    pub(crate) fn report_bg(&self, task: &str, e: &Error) {
        if let Some(cb) = &self.opts.on_bg_error {
            cb(task, e);
        }
    }

    pub fn new_file_number(&self) -> u64 {
        self.next_file.fetch_add(1, Ordering::SeqCst)
    }

    pub fn level_target(&self, level: usize) -> u64 {
        let mut t = self.opts.level_base_bytes.max(1);
        for _ in 1..level {
            t = t.saturating_mul(self.opts.level_multiplier.max(2));
        }
        t
    }

    /// Gets a consistent (view, sequence number). Only a view that has not changed while the sequence number was read is sure to contain everything up to it.
    pub fn acquire(&self) -> (Arc<SuperVersion>, u64) {
        loop {
            let sv = self.sv.read().unwrap_or_else(|e| e.into_inner()).clone();
            let seq = self.visible_seq.load(Ordering::Acquire);
            if Arc::ptr_eq(&sv, &self.sv.read().unwrap_or_else(|e| e.into_inner())) {
                return (sv, seq);
            }
        }
    }

    pub(crate) fn install_sv(&self, st: &State, mem: Arc<MemTable>) {
        let sv = Arc::new(SuperVersion { mem, imm: st.imm.clone(), version: st.version.clone() });
        *self.sv.write().unwrap_or_else(|e| e.into_inner()) = sv;
    }

    pub(crate) fn current_mem(&self) -> Arc<MemTable> {
        self.sv.read().unwrap_or_else(|e| e.into_inner()).mem.clone()
    }

    /// Finds the newest version of a key up to `seq` in a view (it may be a tombstone).
    pub fn find(&self, sv: &SuperVersion, key: &[u8], seq: u64) -> Result<Option<Found>> {
        if let Some(f) = sv.mem.get(key, seq) {
            return Ok(Some(f));
        }
        if let Some(imm) = &sv.imm {
            if let Some(f) = imm.get(key, seq) {
                return Ok(Some(f));
            }
        }
        for f in &sv.version.levels[0] {
            if f.smallest_user() <= key && key <= f.largest_user() && f.min_seq <= seq {
                if !f.table.may_contain(key) {
                    self.counters.bloom_skips.fetch_add(1, Ordering::Relaxed);
                    continue;
                }
                if let Some(found) = f.table.get(key, seq)? {
                    return Ok(Some(found));
                }
            }
        }
        for level in 1..NUM_LEVELS {
            if let Some(f) = sv.version.find_in_level(level, key) {
                if let Some(found) = f.table.get(key, seq)? {
                    return Ok(Some(found));
                }
            }
        }
        Ok(None)
    }

    /// Turns the result of a lookup into a live key: a tombstone and an expired value both count as absent.
    pub fn live(found: Option<Found>, now: u64, file_hint: &str) -> Result<Option<Entry>> {
        match found {
            Some(f) if f.kind == KIND_PUT => {
                let (expire, v) =
                    decode_value(&f.value).ok_or_else(|| Error::corruption("err.corrupt.sst_content", vec![("file", file_hint.to_string()), ("detail", "value encoding".to_string())]))?;
                if expire != 0 && expire <= now {
                    Ok(None)
                } else {
                    Ok(Some(Entry { value: v.to_vec(), expire }))
                }
            }
            _ => Ok(None),
        }
    }

    pub(crate) fn internal_iter(&self, sv: &SuperVersion, fill_cache: bool) -> MergingIter {
        let mut children: Vec<Box<dyn InternalIter>> = Vec::new();
        children.push(Box::new(MemIter::new(sv.mem.clone())));
        if let Some(imm) = &sv.imm {
            children.push(Box::new(MemIter::new(imm.clone())));
        }
        for f in &sv.version.levels[0] {
            children.push(Box::new(TableIter::new(f.table.clone(), fill_cache)));
        }
        for level in 1..NUM_LEVELS {
            let files = &sv.version.levels[level];
            if !files.is_empty() {
                children.push(Box::new(LevelIter::new(files.iter().map(|f| (f.largest.clone(), f.table.clone())).collect(), fill_cache)));
            }
        }
        MergingIter::new(children)
    }

    fn make_iter(&self, sv: Arc<SuperVersion>, seq: u64, start: &[u8], end: Option<Vec<u8>>, now: u64) -> DbIter {
        let merged = self.internal_iter(&sv, true);
        DbIter { merged, seq, end, now, start: Some(start.to_vec()), _sv: sv, done: false }
    }

    /// Freezes the memtable when needed and waits for flushes. The caller holds the write lock.
    fn make_room(&self, ws: &mut WriteState, force: bool) -> Result<()> {
        let mut force = force;
        let mut waited: Option<Instant> = None;
        loop {
            if let Some(e) = self.fatal_error() {
                return Err(e);
            }
            if !force && ws.mem.approx_size() < self.opts.memtable_size {
                break;
            }
            if force && ws.mem.is_empty() {
                break;
            }
            let mut st = lock(&self.state);
            let l0 = st.version.levels[0].len();
            // without a background compaction thread (in tests) nobody would ever reduce L0, so do not wait for that
            if st.imm.is_some() || (self.opts.background_compaction && l0 >= self.opts.l0_stall_trigger) {
                // the previous memtable is not flushed yet, or too many files are in L0: wait for the background threads
                if st.imm.is_some() {
                    if let Some(e) = &st.flush_error {
                        return Err(Error::new("io", "err.write_stalled", vec![("detail", e.to_string())]));
                    }
                } else if let Some(e) = &st.compaction_error {
                    return Err(Error::new("io", "err.write_stalled", vec![("detail", e.to_string())]));
                }
                if self.shutdown.load(Ordering::Acquire) {
                    return Err(Error::new("shutdown", "err.shutting_down", vec![]));
                }
                if waited.is_none() {
                    waited = Some(Instant::now());
                    self.counters.stalls.fetch_add(1, Ordering::Relaxed);
                }
                self.cond.notify_all();
                st = self.cond.wait_timeout(st, Duration::from_millis(50)).unwrap_or_else(|e| e.into_inner()).0;
                drop(st);
                continue;
            }
            // freeze the current memtable and start a new WAL
            if let Err(e) = ws.wal.sync_all() {
                self.set_fatal(&e);
                return Err(e);
            }
            let number = self.new_file_number();
            let wal = Arc::new(Wal::create(&self.dir, number, self.opts.faults.clone())?);
            let mem = Arc::new(MemTable::new(number));
            st.imm = Some(ws.mem.clone());
            st.mem_wal_number = number;
            ws.mem = mem;
            ws.wal = wal;
            *lock(&self.current_wal) = ws.wal.clone();
            self.install_sv(&st, ws.mem.clone());
            self.cond.notify_all();
            force = false;
        }
        if let Some(t) = waited {
            self.counters.stall_ms.fetch_add(t.elapsed().as_millis() as u64, Ordering::Relaxed);
        }
        Ok(())
    }

    /// Writes the WAL, then the memtable, then publishes the sequence number. The caller holds the write lock. Returns the (WAL, offset) to wait for.
    fn commit_locked(&self, ws: &mut WriteState, batch: &WriteBatch) -> Result<(Arc<Wal>, u64)> {
        for op in &batch.ops {
            if op.key().len() > MAX_KEY_LEN {
                return Err(Error::invalid("err.key_too_large", vec![("max", MAX_KEY_LEN.to_string())]));
            }
        }
        self.make_room(ws, false)?;
        let first = self.visible_seq.load(Ordering::Acquire) + 1;
        let last = first + batch.len() as u64 - 1;
        if last > MAX_SEQ {
            return Err(Error::new("exhausted", "err.seq_exhausted", vec![]));
        }
        let payload = batch.encode(first);
        let end = match ws.wal.append(&payload) {
            Ok(end) => end,
            Err(e) => {
                if ws.wal.is_broken() {
                    self.set_fatal(&e);
                }
                return Err(e);
            }
        };
        self.counters.wal_bytes.fetch_add(payload.len() as u64 + 12, Ordering::Relaxed);
        self.counters.writes.fetch_add(batch.len() as u64, Ordering::Relaxed);
        let mut items = Vec::with_capacity(batch.len());
        for (i, op) in batch.ops.iter().enumerate() {
            let seq = first + i as u64;
            match op {
                Op::Put { key, value, expire } => items.push((key.clone(), seq, KIND_PUT, encode_value(*expire, value))),
                Op::Del { key } => items.push((key.clone(), seq, KIND_DEL, Vec::new())),
            }
        }
        ws.mem.insert_many(items);
        self.visible_seq.store(last, Ordering::Release);
        Ok((ws.wal.clone(), end))
    }

    fn wait_durable(&self, wal: &Wal, end: u64) -> Result<()> {
        if self.opts.sync == SyncPolicy::Always {
            if let Err(e) = wal.sync_upto(end) {
                self.set_fatal(&e);
                return Err(e);
            }
        }
        Ok(())
    }
}

/// Yields the live keys and values in key order, from the snapshot at the time of creation.
pub struct DbIter {
    merged: MergingIter,
    seq: u64,
    end: Option<Vec<u8>>,
    now: u64,
    start: Option<Vec<u8>>,
    _sv: Arc<SuperVersion>,
    done: bool,
}

impl DbIter {
    /// The next live (key, value, expiry).
    #[allow(clippy::should_implement_trait)]
    pub fn next(&mut self) -> Result<Option<Item>> {
        if self.done {
            return Ok(None);
        }
        if let Some(start) = self.start.take() {
            self.merged.seek(&seek_ikey(&start, MAX_SEQ))?;
        }
        loop {
            if !self.merged.valid() {
                self.done = true;
                return Ok(None);
            }
            let (user, seq, kind) = split_ikey(self.merged.key());
            if let Some(end) = &self.end {
                if user >= end.as_slice() {
                    self.done = true;
                    return Ok(None);
                }
            }
            if seq > self.seq {
                self.merged.next()?; // newer than the snapshot: skip
                continue;
            }
            // this is the newest version of this user key that the snapshot can see
            let user = user.to_vec();
            let mut out = None;
            if kind == KIND_PUT {
                let (expire, v) =
                    decode_value(self.merged.value()).ok_or_else(|| Error::corruption("err.corrupt.sst_content", vec![("file", "?".to_string()), ("detail", "value encoding".to_string())]))?;
                if expire == 0 || expire > self.now {
                    out = Some((v.to_vec(), expire));
                }
            }
            // skip the older versions of this user key
            loop {
                self.merged.next()?;
                if !self.merged.valid() || split_ikey(self.merged.key()).0 != user.as_slice() {
                    break;
                }
            }
            if let Some((v, expire)) = out {
                return Ok(Some((user, v, expire)));
            }
        }
    }
}

/// A snapshot of one moment. As long as it is held, its memtables and files are not reclaimed.
pub struct Snapshot {
    inner: Arc<DbInner>,
    sv: Arc<SuperVersion>,
    seq: u64,
    now: u64,
}

impl Snapshot {
    pub fn seq(&self) -> u64 {
        self.seq
    }

    /// The time when the snapshot was made (expiry is judged by it).
    pub fn now(&self) -> u64 {
        self.now
    }

    pub fn get(&self, key: &[u8]) -> Result<Option<Entry>> {
        DbInner::live(self.inner.find(&self.sv, key, self.seq)?, self.now, "?")
    }

    /// Goes through [start, end); `end` = None means up to the last key.
    pub fn iter(&self, start: &[u8], end: Option<&[u8]>) -> DbIter {
        self.inner.make_iter(self.sv.clone(), self.seq, start, end.map(|e| e.to_vec()), self.now)
    }
}

/// A read-modify-write transaction under the write lock: it reads the newest state, and its writes are committed as one atomic batch.
pub struct Txn<'a> {
    inner: &'a DbInner,
    sv: Arc<SuperVersion>,
    seq: u64,
    now: u64,
    batch: WriteBatch,
    /// The writes of this transaction that are not committed yet (None = deleted); later reads look here first.
    overlay: BTreeMap<Vec<u8>, Option<Entry>>,
}

impl Txn<'_> {
    pub fn now(&self) -> u64 {
        self.now
    }

    pub fn get(&mut self, key: &[u8]) -> Result<Option<Entry>> {
        if let Some(v) = self.overlay.get(key) {
            return Ok(v.clone().filter(|e| e.expire == 0 || e.expire > self.now));
        }
        DbInner::live(self.inner.find(&self.sv, key, self.seq)?, self.now, "?")
    }

    /// The sequence number of the newest version of a key (tombstones included); None when it was never written or compaction has removed it. WATCH uses it to notice a change.
    pub fn latest_seq(&mut self, key: &[u8]) -> Result<Option<u64>> {
        if self.overlay.contains_key(key) {
            return Ok(Some(u64::MAX));
        }
        Ok(self.inner.find(&self.sv, key, self.seq)?.map(|f| f.seq))
    }

    /// Writes. `expire` = 0 means never; a time that has already passed is the same as deleting.
    pub fn put(&mut self, key: &[u8], value: &[u8], expire: u64) {
        if expire != 0 && expire <= self.now {
            self.delete(key);
            return;
        }
        self.batch.put(key, value, expire);
        self.overlay.insert(key.to_vec(), Some(Entry { value: value.to_vec(), expire }));
    }

    pub fn delete(&mut self, key: &[u8]) {
        self.batch.delete(key);
        self.overlay.insert(key.to_vec(), None);
    }

    pub fn pending_ops(&self) -> usize {
        self.batch.len()
    }

    pub fn pending_bytes(&self) -> usize {
        self.batch.approx_bytes()
    }

    /// Goes through the live keys in [start, end) in key order, the uncommitted writes of this transaction included. Stops when the callback returns false.
    pub fn scan(&mut self, start: &[u8], end: Option<&[u8]>, f: &mut ScanFn) -> Result<()> {
        let mut it = self.inner.make_iter(self.sv.clone(), self.seq, start, end.map(|e| e.to_vec()), self.now);
        if self.overlay.is_empty() {
            while let Some((k, v, x)) = it.next()? {
                if !f(&k, &v, x) {
                    break;
                }
            }
            return Ok(());
        }
        let upper = match end {
            Some(e) => Bound::Excluded(e.to_vec()),
            None => Bound::Unbounded,
        };
        if let Some(e) = end {
            if e <= start {
                return Ok(());
            }
        }
        let mut ov = self.overlay.range::<Vec<u8>, _>((Bound::Included(start.to_vec()), upper)).peekable();
        let mut cur = it.next()?;
        let now = self.now;
        loop {
            let take_overlay = match (&cur, ov.peek()) {
                (None, None) => break,
                (Some(_), None) => false,
                (None, Some(_)) => true,
                (Some((dk, _, _)), Some((ok, _))) => ok.as_slice() <= dk.as_slice(),
            };
            if take_overlay {
                let (ok, oe) = ov.next().unwrap_or_else(|| unreachable!());
                if let Some((dk, _, _)) = &cur {
                    if dk == ok {
                        cur = it.next()?; // overwritten by this transaction
                    }
                }
                if let Some(e) = oe {
                    if (e.expire == 0 || e.expire > now) && !f(ok, &e.value, e.expire) {
                        break;
                    }
                }
            } else if let Some((dk, dv, dx)) = cur.take() {
                if !f(&dk, &dv, dx) {
                    break;
                }
                cur = it.next()?;
            }
        }
        Ok(())
    }
}

impl Db {
    /// Opens (or creates) a data directory, replays the WAL to recover from a crash, and starts the background threads.
    pub fn open(dir: &Path, opts: Options) -> Result<Db> {
        let started = Instant::now();
        env::create_dir_all(dir).map_err(|e| Error::io(dir.display(), e))?;
        let lock_file = acquire_lock(dir)?;
        let cache = Arc::new(BlockCache::new(opts.block_cache_bytes));
        let names = list_dir(dir)?;
        let manifest_state = version::load_manifest(dir)?;
        let mut info = RecoveryInfo::default();

        let mut st0 = match manifest_state {
            Some(s) => s,
            None => {
                // no CURRENT: this is a new database only when the directory really holds no data files
                if names.iter().any(|n| matches!(classify(n), FileKind::Sst(_) | FileKind::Wal(_))) {
                    return Err(Error::corruption("err.corrupt.current", vec![("file", "CURRENT".to_string())]));
                }
                info.fresh = true;
                version::ManifestState { next_file: 1, ..Default::default() }
            }
        };

        // open every table file that the manifest names
        let mut files: Vec<(usize, Arc<FileMeta>)> = Vec::new();
        for d in &st0.files {
            files.push((d.level, version::open_file(dir, d, Some(cache.clone()))?));
        }
        let mut ver = Version::empty().apply(&VersionEdit::default(), &files);
        ver.check_invariants().map_err(|d| Error::corruption("err.corrupt.manifest", vec![("file", "MANIFEST".to_string()), ("detail", d)]))?;
        info.tables = files.len() as u64;

        // new file numbers must be larger than any number in the directory (orphans included), so that nothing is overwritten
        let mut max_number = st0.next_file.saturating_sub(1).max(st0.manifest_number);
        let mut wals: Vec<u64> = Vec::new();
        for n in &names {
            match classify(n) {
                FileKind::Sst(x) | FileKind::Manifest(x) => max_number = max_number.max(x),
                FileKind::Wal(x) => {
                    max_number = max_number.max(x);
                    if x >= st0.log_number {
                        wals.push(x);
                    }
                }
                _ => {}
            }
        }
        wals.sort();
        let next_file = AtomicU64::new(max_number + 1);
        // In normal operation the WAL named by log_number always exists: it is created before it is entered, and deleted only
        // after a newer log_number is on the disk. If it is missing, the manifest is outdated or somebody deleted the log.
        if !info.fresh && !wals.contains(&st0.log_number) {
            return Err(Error::corruption("err.corrupt.missing_file", vec![("file", wal_name(st0.log_number))]));
        }
        // the sequence numbers in the WAL must go on without a gap from the point in the manifest: this reveals a missing record or a missing file
        let mut expected = st0.last_seq + 1;
        let mut last_seq = st0.last_seq;
        for f in ver.levels.iter().flatten() {
            last_seq = last_seq.max(f.max_seq);
        }

        // replay the WAL
        let mut mem = Arc::new(MemTable::new(0));
        let mut new_tables: Vec<(usize, Arc<FileMeta>)> = Vec::new();
        let mut stop = false;
        for (i, number) in wals.iter().enumerate() {
            if stop {
                break;
            }
            let path = dir.join(wal_name(*number));
            let is_last = i + 1 == wals.len();
            let mode = if opts.salvage_wal {
                TailMode::Salvage
            } else if is_last {
                TailMode::TornTail
            } else {
                TailMode::Strict
            };
            let log = read_log(&path, WAL_MAGIC, mode)?;
            info.wal_files += 1;
            info.wal_dropped_bytes += log.dropped;
            if log.dropped > 0 && opts.salvage_wal {
                info.salvaged = true;
                // a log in the middle was cut short: the later ones must not be replayed, or the history would have a hole
                stop = !is_last;
            }
            for r in &log.records {
                let bad = || Error::corruption("err.corrupt.wal_batch", vec![("file", wal_name(*number)), ("offset", r.start.to_string())]);
                let decoded = super::batch::WriteBatch::decode(&log.data[r.clone()]);
                let (seq, ops) = match decoded {
                    Some(x) if x.0 == expected && x.0 + x.1.len() as u64 <= MAX_SEQ + 1 => x,
                    _ if opts.salvage_wal => {
                        info.salvaged = true;
                        stop = true;
                        break;
                    }
                    _ => return Err(bad()),
                };
                let mut items = Vec::with_capacity(ops.len());
                let n = ops.len() as u64;
                for (j, op) in ops.into_iter().enumerate() {
                    let s = seq + j as u64;
                    match op {
                        Op::Put { key, value, expire } => items.push((key, s, KIND_PUT, encode_value(expire, &value))),
                        Op::Del { key } => items.push((key, s, KIND_DEL, Vec::new())),
                    }
                }
                mem.insert_many(items);
                expected = seq + n;
                if n > 0 {
                    last_seq = last_seq.max(seq + n - 1);
                }
                info.wal_records += 1;
                info.wal_ops += n;
                if mem.approx_size() >= opts.memtable_size {
                    let id = next_file.fetch_add(1, Ordering::SeqCst);
                    if let Some(f) = super::compaction::write_memtable(dir, &opts, &cache, &mem, id, u64::MAX, 0)? {
                        new_tables.push((0, f));
                    }
                    mem = Arc::new(MemTable::new(0));
                }
            }
        }
        if !mem.is_empty() {
            let id = next_file.fetch_add(1, Ordering::SeqCst);
            if let Some(f) = super::compaction::write_memtable(dir, &opts, &cache, &mem, id, u64::MAX, 0)? {
                new_tables.push((0, f));
            }
        }
        if !new_tables.is_empty() {
            ver = ver.apply(&VersionEdit::default(), &new_tables);
        }

        // a new WAL and a new manifest (a full snapshot), then CURRENT is switched atomically
        let clock_now = match &opts.clock {
            Some(c) => c(),
            None => crate::util::system_now_ms(),
        };
        let clock_hw = st0.clock.max(clock_now);
        let wal_number = next_file.fetch_add(1, Ordering::SeqCst);
        let wal = Arc::new(Wal::create(dir, wal_number, opts.faults.clone())?);
        let manifest_number = next_file.fetch_add(1, Ordering::SeqCst);
        let snapshot = VersionEdit {
            log_number: Some(wal_number),
            next_file: Some(next_file.load(Ordering::SeqCst)),
            last_seq: Some(last_seq),
            clock: Some(clock_hw),
            clear_all: true,
            deleted: Vec::new(),
            added: ver.all_files().iter().map(|(l, f)| FileDesc::of(*l, f)).collect(),
        };
        let manifest = match Manifest::create(dir, manifest_number, &snapshot, opts.faults.clone()) {
            Ok(m) => m,
            Err(e) => {
                let _ = std::fs::remove_file(wal.path());
                return Err(e);
            }
        };
        if let Some(e) = &manifest.dir_sync_error {
            // CURRENT names the new manifest already (a full snapshot), so the state on the disk is consistent; but it may not have reached the disk, so do not go on
            return Err(e.clone());
        }
        st0.files.clear();

        // clean up: old WALs, old manifests, table files that the manifest does not name, temporary files
        let live: std::collections::HashSet<u64> = ver.levels.iter().flatten().map(|f| f.id).collect();
        for n in list_dir(dir)? {
            let remove = match classify(&n) {
                FileKind::Sst(x) => !live.contains(&x),
                FileKind::Wal(x) => x < wal_number,
                FileKind::Manifest(x) => x != manifest_number,
                FileKind::Temp => true,
                FileKind::Other => false,
            };
            if remove {
                let _ = std::fs::remove_file(dir.join(&n));
            }
        }
        let _ = env::sync_dir(dir);

        let mem = Arc::new(MemTable::new(wal_number));
        let version = Arc::new(ver);
        info.duration_ms = started.elapsed().as_millis() as u64;
        let state = State {
            version: version.clone(),
            manifest,
            imm: None,
            mem_wal_number: wal_number,
            epoch: 0,
            flush_error: None,
            compaction_error: None,
            compact_pointer: vec![Vec::new(); NUM_LEVELS],
            log_number: wal_number,
            flushed_seq: last_seq,
        };
        let inner = Arc::new(DbInner {
            dir: dir.to_path_buf(),
            _lock: lock_file,
            cache,
            write: Mutex::new(WriteState { mem: mem.clone(), wal: wal.clone() }),
            state: Mutex::new(state),
            cond: Condvar::new(),
            sv: RwLock::new(Arc::new(SuperVersion { mem, imm: None, version })),
            visible_seq: AtomicU64::new(last_seq),
            next_file,
            clock_hw: AtomicU64::new(clock_hw),
            current_wal: Mutex::new(wal),
            shutdown: AtomicBool::new(false),
            fatal: Mutex::new(None),
            compaction_lock: Mutex::new(()),
            counters: Counters::default(),
            recovery: info,
            opts,
        });

        let mut threads = Vec::new();
        let spawn = |name: &str, f: Box<dyn FnOnce() + Send>| std::thread::Builder::new().name(name.to_string()).spawn(f).map_err(|e| Error::io("thread", e));
        {
            let i = inner.clone();
            threads.push(spawn("strata-flush", Box::new(move || super::compaction::flush_loop(i)))?);
        }
        if inner.opts.background_compaction {
            let i = inner.clone();
            threads.push(spawn("strata-compact", Box::new(move || super::compaction::compaction_loop(i)))?);
        }
        if let SyncPolicy::Interval(ms) = inner.opts.sync {
            let i = inner.clone();
            threads.push(spawn("strata-sync", Box::new(move || sync_loop(i, ms.max(1))))?);
        }
        Ok(Db { inner, threads: Mutex::new(threads) })
    }

    pub fn recovery_info(&self) -> &RecoveryInfo {
        &self.inner.recovery
    }

    pub fn dir(&self) -> &Path {
        &self.inner.dir
    }

    pub fn options(&self) -> &Options {
        &self.inner.opts
    }

    /// The current time (never goes back, Unix ms).
    pub fn now(&self) -> u64 {
        self.inner.now()
    }

    pub fn snapshot(&self) -> Snapshot {
        let (sv, seq) = self.inner.acquire();
        Snapshot { inner: self.inner.clone(), sv, seq, now: self.inner.now() }
    }

    pub fn get_entry(&self, key: &[u8]) -> Result<Option<Entry>> {
        let (sv, seq) = self.inner.acquire();
        DbInner::live(self.inner.find(&sv, key, seq)?, self.inner.now(), "?")
    }

    pub fn get(&self, key: &[u8]) -> Result<Option<Vec<u8>>> {
        Ok(self.get_entry(key)?.map(|e| e.value))
    }

    /// The sequence number of the newest version of a key (tombstones included); None when it was never written or compaction has removed it. WATCH uses it to notice a change.
    pub fn latest_seq(&self, key: &[u8]) -> Result<Option<u64>> {
        let (sv, seq) = self.inner.acquire();
        Ok(self.inner.find(&sv, key, seq)?.map(|f| f.seq))
    }

    /// Applies a batch atomically. Depending on the sync policy, the data is on the disk when this returns (always) or only with the operating system.
    pub fn write(&self, batch: WriteBatch) -> Result<()> {
        if batch.is_empty() {
            return Ok(());
        }
        let (wal, end) = {
            let mut ws = lock(&self.inner.write);
            self.inner.commit_locked(&mut ws, &batch)?
        };
        self.inner.wait_durable(&wal, end)
    }

    pub fn put(&self, key: &[u8], value: &[u8]) -> Result<()> {
        let mut b = WriteBatch::new();
        b.put(key, value, 0);
        self.write(b)
    }

    /// Writes with a time of expiry (Unix ms).
    pub fn put_with_expire(&self, key: &[u8], value: &[u8], expire: u64) -> Result<()> {
        let mut b = WriteBatch::new();
        b.put(key, value, expire);
        self.write(b)
    }

    pub fn delete(&self, key: &[u8]) -> Result<()> {
        let mut b = WriteBatch::new();
        b.delete(key);
        self.write(b)
    }

    /// A read-modify-write under the write lock. The closure reads the newest state through `Txn` and collects its writes;
    /// when it returns Ok they are committed as one atomic batch, when it returns Err nothing is written.
    pub fn update<R>(&self, f: impl FnOnce(&mut Txn) -> Result<R>) -> Result<R> {
        let mut ws = lock(&self.inner.write);
        let (sv, seq) = self.inner.acquire();
        let mut txn = Txn { inner: &self.inner, sv, seq, now: self.inner.now(), batch: WriteBatch::new(), overlay: BTreeMap::new() };
        let r = f(&mut txn)?;
        let batch = std::mem::take(&mut txn.batch);
        drop(txn);
        if batch.is_empty() {
            return Ok(r);
        }
        let (wal, end) = self.inner.commit_locked(&mut ws, &batch)?;
        drop(ws);
        self.inner.wait_durable(&wal, end)?;
        Ok(r)
    }

    /// Goes through the current snapshot of [start, end).
    pub fn iter(&self, start: &[u8], end: Option<&[u8]>) -> DbIter {
        self.snapshot().iter(start, end)
    }

    /// Flushes the memtable to an SSTable and waits until that is done.
    pub fn flush(&self) -> Result<()> {
        {
            let mut ws = lock(&self.inner.write);
            self.inner.make_room(&mut ws, true)?;
        }
        let mut st = lock(&self.inner.state);
        loop {
            if st.imm.is_none() {
                return Ok(());
            }
            if let Some(e) = &st.flush_error {
                return Err(e.clone());
            }
            if self.inner.shutdown.load(Ordering::Acquire) {
                return Err(Error::new("shutdown", "err.shutting_down", vec![]));
            }
            self.inner.cond.notify_all();
            st = self.inner.cond.wait_timeout(st, Duration::from_millis(50)).unwrap_or_else(|e| e.into_inner()).0;
        }
    }

    /// Empties the whole database (FLUSHDB). Atomic and safe against a crash: the manifest records "everything cleared", the old files are deleted afterwards.
    pub fn clear(&self) -> Result<()> {
        let inner = &self.inner;
        let mut ws = lock(&inner.write);
        if let Some(e) = inner.fatal_error() {
            return Err(e);
        }
        let mut st = lock(&inner.state);
        let number = inner.new_file_number();
        let wal = Arc::new(Wal::create(&inner.dir, number, inner.opts.faults.clone())?);
        let edit = VersionEdit {
            clear_all: true,
            log_number: Some(number),
            next_file: Some(inner.next_file.load(Ordering::SeqCst)),
            last_seq: Some(inner.visible_seq.load(Ordering::Acquire)),
            clock: Some(inner.now()),
            ..Default::default()
        };
        if let Err(e) = st.manifest.append(&edit) {
            let _ = std::fs::remove_file(wal.path());
            return Err(e);
        }
        for f in st.version.levels.iter().flatten() {
            f.table.mark_obsolete();
        }
        st.version = Arc::new(Version::empty());
        st.imm = None;
        st.epoch += 1;
        st.mem_wal_number = number;
        st.log_number = number;
        st.flushed_seq = inner.visible_seq.load(Ordering::Acquire);
        st.flush_error = None;
        st.compaction_error = None;
        st.compact_pointer = vec![Vec::new(); NUM_LEVELS];
        ws.mem = Arc::new(MemTable::new(number));
        ws.wal = wal;
        *lock(&inner.current_wal) = ws.wal.clone();
        inner.install_sv(&st, ws.mem.clone());
        inner.remove_old_wals(number);
        inner.cond.notify_all();
        Ok(())
    }

    /// Full compaction: merges all data into one level and removes every tombstone, expired key and old version.
    pub fn compact_all(&self) -> Result<()> {
        self.flush()?;
        super::compaction::compact_everything(&self.inner)
    }

    /// Does what one round of the background compaction would do (for tests that switch the thread off). Returns whether anything was compacted.
    pub fn compact_once(&self) -> Result<bool> {
        super::compaction::run_one(&self.inner)
    }

    pub fn stats(&self) -> DbStats {
        let inner = &self.inner;
        let (sv, seq) = inner.acquire();
        let c = &inner.counters;
        let (flush_error, compaction_error) = {
            let st = lock(&inner.state);
            (st.flush_error.clone(), st.compaction_error.clone())
        };
        let mut levels = Vec::new();
        for l in 0..NUM_LEVELS {
            levels.push(LevelStats {
                level: l,
                files: sv.version.levels[l].len(),
                bytes: sv.version.level_bytes(l),
                entries: sv.version.levels[l].iter().map(|f| f.entries).sum(),
                target_bytes: if l == 0 { 0 } else { inner.level_target(l) },
            });
        }
        let imm_bytes = sv.imm.as_ref().map(|m| m.approx_size()).unwrap_or(0);
        let imm_entries = sv.imm.as_ref().map(|m| m.entries()).unwrap_or(0);
        DbStats {
            sst_files: sv.version.total_files(),
            sst_bytes: sv.version.total_bytes(),
            sst_entries: sv.version.total_entries(),
            memtable_bytes: sv.mem.approx_size(),
            memtable_entries: sv.mem.entries(),
            imm_bytes,
            wal_bytes: lock(&inner.current_wal).size(),
            index_filter_bytes: sv.version.levels.iter().flatten().map(|f| f.table.memory_bytes()).sum(),
            cache_used: inner.cache.used_bytes(),
            cache_capacity: inner.cache.capacity(),
            cache_hits: inner.cache.hits.load(Ordering::Relaxed),
            cache_misses: inner.cache.misses.load(Ordering::Relaxed),
            cache_evictions: inner.cache.evictions.load(Ordering::Relaxed),
            last_seq: seq,
            flushes: c.flushes.load(Ordering::Relaxed),
            flush_bytes: c.flush_bytes.load(Ordering::Relaxed),
            compactions: c.compactions.load(Ordering::Relaxed),
            trivial_moves: c.trivial_moves.load(Ordering::Relaxed),
            compaction_bytes_in: c.compaction_bytes_in.load(Ordering::Relaxed),
            compaction_bytes_out: c.compaction_bytes_out.load(Ordering::Relaxed),
            compaction_dropped: c.compaction_dropped.load(Ordering::Relaxed),
            compaction_last_ms: c.compaction_last_ms.load(Ordering::Relaxed),
            compaction_total_ms: c.compaction_total_ms.load(Ordering::Relaxed),
            compaction_running: c.compaction_running.load(Ordering::Relaxed),
            stalls: c.stalls.load(Ordering::Relaxed),
            stall_ms: c.stall_ms.load(Ordering::Relaxed),
            wal_written_bytes: c.wal_bytes.load(Ordering::Relaxed),
            writes: c.writes.load(Ordering::Relaxed),
            disk_bytes: dir_size(&inner.dir),
            flush_error,
            compaction_error,
            fatal_error: inner.fatal_error(),
            approx_keys: sv.version.total_entries() + sv.mem.entries() as u64 + imm_entries as u64,
            levels,
        }
    }

    /// Stops the background threads and syncs the WAL. This handle must not be used for writing afterwards.
    pub fn close(&self) -> Result<()> {
        let inner = &self.inner;
        if inner.shutdown.swap(true, Ordering::AcqRel) {
            return Ok(());
        }
        {
            let _st = lock(&inner.state);
            inner.cond.notify_all();
        }
        for h in lock(&self.threads).drain(..) {
            let _ = h.join();
        }
        let ws = lock(&inner.write);
        let res = ws.wal.sync_all();
        let mut st = lock(&inner.state);
        // record the highest clock value (last_seq must stay: it marks the position before the first record of the WAL)
        let edit = VersionEdit { clock: Some(inner.now()), next_file: Some(inner.next_file.load(Ordering::SeqCst)), ..Default::default() };
        let _ = st.manifest.append(&edit);
        res
    }
}

impl Drop for Db {
    fn drop(&mut self) {
        let _ = self.close();
    }
}

impl DbInner {
    /// When the manifest has grown too large, rewrites it as one snapshot and switches CURRENT. The caller holds the state lock.
    pub(crate) fn maybe_rotate_manifest(&self, st: &mut State) {
        if st.manifest.size() < self.opts.manifest_rotate_bytes {
            return;
        }
        let number = self.new_file_number();
        let snapshot = VersionEdit {
            log_number: Some(st.log_number),
            next_file: Some(self.next_file.load(Ordering::SeqCst)),
            last_seq: Some(st.flushed_seq),
            clock: Some(self.now()),
            clear_all: true,
            deleted: Vec::new(),
            added: st.version.all_files().iter().map(|(l, f)| FileDesc::of(*l, f)).collect(),
        };
        match Manifest::create(&self.dir, number, &snapshot, self.opts.faults.clone()) {
            Ok(m) => {
                let old = st.manifest.path().to_path_buf();
                let sync_error = m.dir_sync_error.clone();
                st.manifest = m;
                match sync_error {
                    // the switch of CURRENT may not be on the disk: keep the old manifest and make the database read-only
                    Some(e) => {
                        self.set_fatal(&e);
                        self.report_bg("manifest", &e);
                    }
                    None => {
                        let _ = std::fs::remove_file(old);
                    }
                }
            }
            // not switched: go on with the old manifest and try again later
            Err(e) => self.report_bg("manifest", &e),
        }
    }

    pub(crate) fn remove_old_wals(&self, keep_from: u64) {
        if let Ok(names) = list_dir(&self.dir) {
            for n in names {
                if let FileKind::Wal(x) = classify(&n) {
                    if x < keep_from {
                        let _ = std::fs::remove_file(self.dir.join(&n));
                    }
                }
            }
        }
    }
}

/// The background fsync thread of the `Interval` policy.
fn sync_loop(inner: Arc<DbInner>, ms: u64) {
    let step = Duration::from_millis(ms.min(50));
    let mut elapsed = Duration::ZERO;
    while !inner.shutdown.load(Ordering::Acquire) {
        std::thread::sleep(step);
        elapsed += step;
        if elapsed < Duration::from_millis(ms) {
            continue;
        }
        elapsed = Duration::ZERO;
        let wal = lock(&inner.current_wal).clone();
        if wal.dirty() {
            if let Err(e) = wal.sync_all() {
                inner.set_fatal(&e);
                inner.report_bg("wal-sync", &e);
            }
        }
    }
}
