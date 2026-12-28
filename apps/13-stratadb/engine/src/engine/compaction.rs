//! Flush and compaction: writes memtables to L0 files, and merges the levels in the background.

use super::cache::BlockCache;
use super::db::{lock, DbInner, Options, State};
use super::format::{decode_value, make_ikey, split_ikey, KIND_DEL, KIND_PUT};
use super::iter::{InternalIter, LevelIter, MemIter, MergingIter};
use super::memtable::MemTable;
use super::sstable::{sst_name, BuiltTable, Table, TableBuilder, TableIter};
use super::version::{FileDesc, FileMeta, Version, VersionEdit, NUM_LEVELS};
use crate::error::{Error, Result};
use std::path::Path;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::{Duration, Instant};

/// Parameters of the merged stream.
pub(crate) struct StreamParams<'a> {
    pub dir: &'a Path,
    pub opts: &'a Options,
    /// A version with a sequence number <= this may be dropped as soon as a newer one hides it.
    pub smallest_snapshot: u64,
    pub now: u64,
    /// Whether a deeper level may still hold this user key (then its tombstone must be kept).
    pub may_exist_below: &'a dyn Fn(&[u8]) -> bool,
    /// Target size of the output files; 0 means one file.
    pub target_file_size: u64,
}

/// Writes the content of an internal iterator to several SSTables and drops the records that are no longer needed.
/// `alloc` hands out new file numbers. Returns the list of (file number, summary) and the number of dropped records.
pub(crate) fn write_stream(p: &StreamParams, iter: &mut dyn InternalIter, alloc: &mut dyn FnMut() -> u64) -> Result<(Vec<(u64, BuiltTable)>, u64)> {
    let mut outputs: Vec<(u64, BuiltTable)> = Vec::new();
    let mut current: Option<(u64, TableBuilder)> = None;
    let mut dropped = 0u64;
    let res = (|| -> Result<()> {
        let mut last_user: Option<Vec<u8>> = None;
        // sequence number of the previous (newer) record of the same user key; None means that this record is the newest version of its key
        let mut newer_seq: Option<u64> = None;
        let mut out_last_user: Vec<u8> = Vec::new();
        while iter.valid() {
            let (user, seq, kind) = split_ikey(iter.key());
            if last_user.as_deref() != Some(user) {
                last_user = Some(user.to_vec());
                newer_seq = None;
            }
            let mut keep = true;
            let mut as_tombstone = false;
            if newer_seq.map(|s| s <= p.smallest_snapshot).unwrap_or(false) {
                keep = false; // hidden by a newer version that every reader can see
            } else {
                let expired = kind == KIND_PUT && {
                    let (expire, _) =
                        decode_value(iter.value()).ok_or_else(|| Error::corruption("err.corrupt.sst_content", vec![("file", "?".to_string()), ("detail", "value encoding".to_string())]))?;
                    expire != 0 && expire <= p.now
                };
                if kind == KIND_DEL || expired {
                    if seq <= p.smallest_snapshot && !(p.may_exist_below)(user) {
                        keep = false; // nothing older is left below that it would have to hide
                    } else if expired {
                        as_tombstone = true; // an expired value takes no more space, but it still has to hide older versions in deeper levels
                    }
                }
            }
            newer_seq = Some(seq);
            if keep {
                // a new output file begins only between two user keys: all versions of a key must be in one file
                if p.target_file_size > 0 && out_last_user.as_slice() != user {
                    if let Some((_, b)) = &current {
                        if b.estimated_size() >= p.target_file_size {
                            if let Some((id, b)) = current.take() {
                                outputs.push((id, b.finish()?));
                            }
                        }
                    }
                }
                if current.is_none() {
                    let id = alloc();
                    let b = TableBuilder::create(&p.dir.join(sst_name(id)), p.opts.block_size, p.opts.bloom_bits_per_key, p.opts.faults.clone())?;
                    current = Some((id, b));
                }
                if let Some((_, b)) = &mut current {
                    if as_tombstone {
                        b.add(&make_ikey(user, seq, KIND_DEL), &[])?;
                    } else {
                        b.add(iter.key(), iter.value())?;
                    }
                }
                if out_last_user.as_slice() != user {
                    out_last_user.clear();
                    out_last_user.extend_from_slice(user);
                }
            } else {
                dropped += 1;
            }
            iter.next()?;
        }
        if let Some((id, b)) = current.take() {
            outputs.push((id, b.finish()?));
        }
        // the manifest may name these files only when their directory entries are on the disk
        super::env::sync_dir(p.dir).map_err(|e| Error::io(p.dir.display(), e))
    })();
    match res {
        Ok(()) => Ok((outputs, dropped)),
        Err(e) => {
            if let Some((_, b)) = current.take() {
                b.abandon();
            }
            for (id, _) in &outputs {
                let _ = std::fs::remove_file(p.dir.join(sst_name(*id)));
            }
            Err(e)
        }
    }
}

fn open_output(dir: &Path, cache: &Arc<BlockCache>, id: u64, built: &BuiltTable) -> Result<Arc<FileMeta>> {
    let table = Table::open(&dir.join(sst_name(id)), id, Some(cache.clone()))?;
    Ok(Arc::new(FileMeta {
        id,
        size: built.size,
        entries: built.entries,
        smallest: built.smallest.clone(),
        largest: built.largest.clone(),
        min_seq: built.min_seq,
        max_seq: built.max_seq,
        table: Arc::new(table),
    }))
}

/// Writes one memtable to one L0 file. None when the memtable is empty (or every record may be dropped).
pub(crate) fn write_memtable(dir: &Path, opts: &Options, cache: &Arc<BlockCache>, mem: &Arc<MemTable>, id: u64, smallest_snapshot: u64, now: u64) -> Result<Option<Arc<FileMeta>>> {
    let mut it = MemIter::new(mem.clone());
    it.seek_to_first()?;
    let params = StreamParams { dir, opts, smallest_snapshot, now, may_exist_below: &|_| true, target_file_size: 0 };
    let mut used = false;
    let (outputs, _) = write_stream(&params, &mut it, &mut || {
        used = true;
        id
    })?;
    match outputs.into_iter().next() {
        Some((id, built)) => match open_output(dir, cache, id, &built) {
            Ok(f) => Ok(Some(f)),
            Err(e) => {
                let _ = std::fs::remove_file(dir.join(sst_name(id)));
                Err(e)
            }
        },
        None => Ok(None),
    }
}

/// The flush thread: writes a frozen memtable to an L0 file and enters it in the manifest.
pub(crate) fn flush_loop(inner: Arc<DbInner>) {
    let mut backoff = false;
    loop {
        let (imm, epoch) = {
            let mut st = lock(&inner.state);
            loop {
                if inner.shutdown.load(Ordering::Acquire) {
                    return;
                }
                if !backoff {
                    if let Some(imm) = &st.imm {
                        break (imm.clone(), st.epoch);
                    }
                }
                let wait = if backoff { 1000 } else { 200 };
                st = inner.cond.wait_timeout(st, Duration::from_millis(wait)).unwrap_or_else(|e| e.into_inner()).0;
                backoff = false;
            }
        };
        let id = inner.new_file_number();
        let snapshot = inner.visible_seq.load(Ordering::Acquire);
        let result = write_memtable(&inner.dir, &inner.opts, &inner.cache, &imm, id, snapshot, inner.now());
        let mut st = lock(&inner.state);
        if st.epoch != epoch {
            // a FLUSHDB came in between: this memtable no longer counts
            if let Ok(Some(f)) = result {
                f.table.mark_obsolete();
            }
            continue;
        }
        let installed = result.and_then(|file| {
            let edit = VersionEdit {
                log_number: Some(st.mem_wal_number),
                next_file: Some(inner.next_file.load(Ordering::SeqCst)),
                last_seq: Some(imm.max_seq()),
                clock: Some(inner.now()),
                added: file.iter().map(|f| FileDesc::of(0, f)).collect(),
                ..Default::default()
            };
            if let Err(e) = st.manifest.append(&edit) {
                if let Some(f) = &file {
                    f.table.mark_obsolete();
                }
                return Err(e);
            }
            let new_files: Vec<(usize, Arc<FileMeta>)> = file.into_iter().map(|f| (0, f)).collect();
            if let Some((_, f)) = new_files.first() {
                inner.counters.flush_bytes.fetch_add(f.size, Ordering::Relaxed);
            }
            st.version = Arc::new(st.version.apply(&edit, &new_files));
            st.imm = None;
            st.flush_error = None;
            st.log_number = st.mem_wal_number;
            st.flushed_seq = st.flushed_seq.max(imm.max_seq());
            inner.maybe_rotate_manifest(&mut st);
            Ok(())
        });
        match installed {
            Ok(()) => {
                inner.counters.flushes.fetch_add(1, Ordering::Relaxed);
                inner.install_sv(&st, inner.current_mem());
                let keep = st.mem_wal_number;
                inner.cond.notify_all();
                drop(st);
                inner.remove_old_wals(keep);
            }
            Err(e) => {
                st.flush_error = Some(e.clone());
                inner.cond.notify_all();
                drop(st);
                inner.report_bg("flush", &e);
                backoff = true;
            }
        }
    }
}

/// One compaction job.
pub(crate) struct Job {
    /// (level, file)
    pub inputs: Vec<(usize, Arc<FileMeta>)>,
    pub output_level: usize,
    pub epoch: u64,
    pub base: Arc<Version>,
    /// Only moves a file to the next level as it is.
    pub trivial: bool,
}

fn user_range(files: &[Arc<FileMeta>]) -> (Vec<u8>, Vec<u8>) {
    let lo = files.iter().map(|f| f.smallest_user()).min().unwrap_or(&[]).to_vec();
    let hi = files.iter().map(|f| f.largest_user()).max().unwrap_or(&[]).to_vec();
    (lo, hi)
}

/// Picks the level that needs compaction most. None when no level does.
pub(crate) fn pick(inner: &DbInner, st: &mut State) -> Option<Job> {
    let v = st.version.clone();
    let mut best: Option<(f64, usize)> = None;
    let l0_score = v.levels[0].len() as f64 / inner.opts.l0_compaction_trigger.max(1) as f64;
    if l0_score >= 1.0 {
        best = Some((l0_score, 0));
    }
    for level in 1..NUM_LEVELS - 1 {
        let score = v.level_bytes(level) as f64 / inner.level_target(level) as f64;
        if score >= 1.0 && best.map(|(s, _)| score > s).unwrap_or(true) {
            best = Some((score, level));
        }
    }
    let (_, level) = best?;
    let mut inputs: Vec<(usize, Arc<FileMeta>)> = Vec::new();
    let from: Vec<Arc<FileMeta>> = if level == 0 {
        v.levels[0].clone()
    } else {
        // round robin: take a file after the point where the last compaction ended
        let ptr = &st.compact_pointer[level];
        let f = v.levels[level].iter().find(|f| ptr.is_empty() || f.largest_user() > ptr.as_slice()).or(v.levels[level].first())?.clone();
        st.compact_pointer[level] = f.largest_user().to_vec();
        vec![f]
    };
    let (lo, hi) = user_range(&from);
    let overlap = v.overlapping(level + 1, &lo, &hi);
    let trivial = level > 0 && overlap.is_empty() && from.len() == 1;
    for f in from {
        inputs.push((level, f));
    }
    for f in overlap {
        inputs.push((level + 1, f));
    }
    Some(Job { inputs, output_level: level + 1, epoch: st.epoch, base: v, trivial })
}

/// Runs a compaction (without holding any lock) and returns the new files.
fn execute(inner: &DbInner, job: &Job) -> Result<Vec<Arc<FileMeta>>> {
    let mut children: Vec<Box<dyn InternalIter>> = Vec::new();
    let mut by_level: Vec<Vec<Arc<FileMeta>>> = (0..NUM_LEVELS).map(|_| Vec::new()).collect();
    for (l, f) in &job.inputs {
        by_level[*l].push(f.clone());
    }
    for (l, files) in by_level.iter_mut().enumerate() {
        if files.is_empty() {
            continue;
        }
        if l == 0 {
            for f in files.iter() {
                children.push(Box::new(TableIter::new(f.table.clone(), false)));
            }
        } else {
            files.sort_by(|a, b| super::format::cmp_ikey(&a.smallest, &b.smallest));
            children.push(Box::new(LevelIter::new(files.iter().map(|f| (f.largest.clone(), f.table.clone())).collect(), false)));
        }
    }
    let mut merged = MergingIter::new(children);
    merged.seek_to_first()?;
    let base = job.base.clone();
    let out_level = job.output_level;
    // Only a level deeper than the output level can hide an older version of the same key:
    // in the input level a key never spans two files, and every file of the output level that overlaps the input range is an input as well.
    let may_exist_below = move |user: &[u8]| -> bool { base.key_may_exist_below(out_level, user) };
    let params = StreamParams {
        dir: &inner.dir,
        opts: &inner.opts,
        smallest_snapshot: inner.visible_seq.load(Ordering::Acquire),
        now: inner.now(),
        may_exist_below: &may_exist_below,
        target_file_size: inner.opts.target_file_size.max(1),
    };
    let (outputs, dropped) = write_stream(&params, &mut merged, &mut || inner.new_file_number())?;
    inner.counters.compaction_dropped.fetch_add(dropped, Ordering::Relaxed);
    let mut files = Vec::new();
    for (id, built) in &outputs {
        match open_output(&inner.dir, &inner.cache, *id, built) {
            Ok(f) => files.push(f),
            Err(e) => {
                for (id, _) in &outputs {
                    let _ = std::fs::remove_file(inner.dir.join(sst_name(*id)));
                }
                return Err(e);
            }
        }
    }
    Ok(files)
}

/// Runs one job and enters the result in the manifest. The caller holds `compaction_lock`.
fn run_job(inner: &DbInner, job: Job) -> Result<()> {
    let started = Instant::now();
    inner.counters.compaction_running.store(true, Ordering::Relaxed);
    let result = if job.trivial { Ok(Vec::new()) } else { execute(inner, &job) };
    inner.counters.compaction_running.store(false, Ordering::Relaxed);
    let outputs = result?;
    let discard = |outputs: &[Arc<FileMeta>]| {
        for f in outputs {
            f.table.mark_obsolete();
        }
    };

    let mut st = lock(&inner.state);
    if st.epoch != job.epoch {
        discard(&outputs);
        return Ok(());
    }
    let mut edit = VersionEdit { next_file: Some(inner.next_file.load(Ordering::SeqCst)), clock: Some(inner.now()), ..Default::default() };
    let new_files: Vec<(usize, Arc<FileMeta>)> = if job.trivial {
        let (l, f) = &job.inputs[0];
        edit.deleted.push((*l, f.id));
        edit.added.push(FileDesc::of(job.output_level, f));
        vec![(job.output_level, f.clone())]
    } else {
        for (l, f) in &job.inputs {
            edit.deleted.push((*l, f.id));
        }
        for f in &outputs {
            edit.added.push(FileDesc::of(job.output_level, f));
        }
        outputs.iter().map(|f| (job.output_level, f.clone())).collect()
    };
    let next = st.version.apply(&edit, &new_files);
    if let Err(detail) = next.check_invariants() {
        // A broken invariant is a bug: rather give up this compaction than enter a wrong version
        discard(&outputs);
        return Err(Error::new("internal", "err.internal", vec![("detail", detail)]));
    }
    if let Err(e) = st.manifest.append(&edit) {
        discard(&outputs);
        return Err(e);
    }
    st.version = Arc::new(next);
    if job.trivial {
        inner.counters.trivial_moves.fetch_add(1, Ordering::Relaxed);
    } else {
        for (_, f) in &job.inputs {
            f.table.mark_obsolete();
        }
        let c = &inner.counters;
        c.compactions.fetch_add(1, Ordering::Relaxed);
        c.compaction_bytes_in.fetch_add(job.inputs.iter().map(|(_, f)| f.size).sum(), Ordering::Relaxed);
        c.compaction_bytes_out.fetch_add(outputs.iter().map(|f| f.size).sum(), Ordering::Relaxed);
        let ms = started.elapsed().as_millis() as u64;
        c.compaction_last_ms.store(ms, Ordering::Relaxed);
        c.compaction_total_ms.fetch_add(ms, Ordering::Relaxed);
    }
    st.compaction_error = None;
    inner.maybe_rotate_manifest(&mut st);
    inner.install_sv(&st, inner.current_mem());
    inner.cond.notify_all();
    Ok(())
}

/// Picks and runs one compaction. Returns whether there was anything to do.
pub(crate) fn run_one(inner: &DbInner) -> Result<bool> {
    let _g = lock(&inner.compaction_lock);
    let job = {
        let mut st = lock(&inner.state);
        pick(inner, &mut st)
    };
    match job {
        Some(job) => {
            run_job(inner, job)?;
            Ok(true)
        }
        None => Ok(false),
    }
}

/// The compaction thread.
pub(crate) fn compaction_loop(inner: Arc<DbInner>) {
    loop {
        if inner.shutdown.load(Ordering::Acquire) {
            return;
        }
        match run_one(&inner) {
            Ok(true) => continue,
            Ok(false) => {
                let st = lock(&inner.state);
                if inner.shutdown.load(Ordering::Acquire) {
                    return;
                }
                let _ = inner.cond.wait_timeout(st, Duration::from_millis(500));
            }
            Err(e) => {
                {
                    let mut st = lock(&inner.state);
                    st.compaction_error = Some(e.clone());
                    inner.cond.notify_all();
                }
                inner.report_bg("compaction", &e);
                // back off after an error, so that a full disk does not make it spin
                for _ in 0..20 {
                    if inner.shutdown.load(Ordering::Acquire) {
                        return;
                    }
                    std::thread::sleep(Duration::from_millis(100));
                }
            }
        }
    }
}

/// Full compaction: merges all files into the deepest level that is not empty (at least L1).
pub(crate) fn compact_everything(inner: &DbInner) -> Result<()> {
    let _g = lock(&inner.compaction_lock);
    let job = {
        let st = lock(&inner.state);
        let v = st.version.clone();
        let inputs = v.all_files();
        if inputs.is_empty() {
            return Ok(());
        }
        let deepest = (0..NUM_LEVELS).rev().find(|l| !v.levels[*l].is_empty()).unwrap_or(0).max(1);
        Job { inputs, output_level: deepest, epoch: st.epoch, base: v, trivial: false }
    };
    run_job(inner, job)
}
