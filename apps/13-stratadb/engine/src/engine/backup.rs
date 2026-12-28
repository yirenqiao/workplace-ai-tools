//! Consistent backup during use, restore, and full verification.

use super::batch::WriteBatch;
use super::db::{acquire_lock, classify, list_dir, lock, Db, FileKind};
use super::env;
use super::format::cmp_ikey;
use super::logfile::{read_log, TailMode};
use super::sstable::{sst_name, Table};
use super::version::{self, FileDesc, Manifest, VersionEdit};
use super::wal::{wal_name, WAL_MAGIC};
use crate::error::{Error, Result};
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering as AtomicOrdering;

#[derive(Clone, Debug, Default)]
pub struct BackupInfo {
    pub files: u64,
    pub bytes: u64,
    pub entries: u64,
    pub last_seq: u64,
    pub duration_ms: u64,
}

/// The result of a verification. An empty `errors` means that everything is sound.
#[derive(Clone, Debug, Default)]
pub struct VerifyReport {
    pub tables: u64,
    pub blocks: u64,
    pub entries: u64,
    pub bytes: u64,
    pub wal_files: u64,
    pub wal_records: u64,
    /// Bytes of a half-written record at the end of the last WAL, which recovery drops (this does not count as damage).
    pub wal_torn_bytes: u64,
    pub manifest_edits: u64,
    pub errors: Vec<Error>,
}

impl VerifyReport {
    pub fn ok(&self) -> bool {
        self.errors.is_empty()
    }
}

/// The target directory must not exist or must be empty.
fn ensure_empty_target(dest: &Path) -> Result<()> {
    match std::fs::read_dir(dest) {
        Ok(mut rd) => {
            if rd.next().is_some() {
                return Err(Error::invalid("err.dest_not_empty", vec![("dir", dest.display().to_string())]));
            }
            Ok(())
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(Error::io(dest.display(), e)),
    }
}

fn partial_path(dest: &Path) -> PathBuf {
    let mut name = dest.file_name().map(|n| n.to_os_string()).unwrap_or_default();
    name.push(".partial");
    dest.with_file_name(name)
}

fn copy_synced(from: &Path, to: &Path) -> Result<u64> {
    std::fs::copy(from, to).map_err(|e| Error::io(to.display(), e))?;
    std::fs::OpenOptions::new().write(true).open(to).and_then(|f| f.sync_all().and_then(|_| f.metadata())).map(|m| m.len()).map_err(|e| Error::io(to.display(), e))
}

/// Renames the finished `.partial` directory to its final name, atomically.
fn publish(tmp: &Path, dest: &Path) -> Result<()> {
    env::sync_dir(tmp).map_err(|e| Error::io(tmp.display(), e))?;
    std::fs::rename(tmp, dest).map_err(|e| Error::io(dest.display(), e))?;
    if let Some(parent) = dest.parent() {
        let parent = if parent.as_os_str().is_empty() { Path::new(".") } else { parent };
        let _ = env::sync_dir(parent);
    }
    Ok(())
}

impl Db {
    /// Backs up to `dest` (which must not exist or must be empty) while reads and writes go on.
    /// The backup is a consistent snapshot of the moment when the memtable was flushed, and it is itself a data directory that can be opened.
    pub fn backup(&self, dest: &Path) -> Result<BackupInfo> {
        let started = std::time::Instant::now();
        ensure_empty_target(dest)?;
        self.flush()?;
        // pin the current version: as long as it is held, compaction does not delete these files
        let (version, last_seq, clock) = {
            let st = lock(&self.inner.state);
            (st.version.clone(), self.inner.visible_seq.load(AtomicOrdering::Acquire), self.inner.now())
        };
        let tmp = partial_path(dest);
        let _ = std::fs::remove_dir_all(&tmp);
        env::create_dir_all(&tmp).map_err(|e| Error::io(tmp.display(), e))?;
        let res = (|| -> Result<BackupInfo> {
            let mut info = BackupInfo { last_seq, ..Default::default() };
            let mut descs = Vec::new();
            let mut max_id = 0;
            for (level, f) in version.all_files() {
                let to = tmp.join(sst_name(f.id));
                info.bytes += copy_synced(f.table.path(), &to)?;
                // verify the copies: checksum of every block, order, number of records
                let t = Table::open(&to, f.id, None)?;
                if t.size != f.size {
                    return Err(Error::corruption("err.corrupt.size_mismatch", vec![("file", sst_name(f.id)), ("expected", f.size.to_string()), ("actual", t.size.to_string())]));
                }
                t.verify()?;
                info.files += 1;
                info.entries += f.entries;
                max_id = max_id.max(f.id);
                descs.push(FileDesc::of(level, &f));
            }
            let snapshot = VersionEdit { clear_all: true, log_number: Some(max_id + 1), next_file: Some(max_id + 3), last_seq: Some(last_seq), clock: Some(clock), added: descs, ..Default::default() };
            // an empty WAL: opening checks that the log named by log_number exists
            super::wal::Wal::create(&tmp, max_id + 1, None)?;
            if let Some(e) = Manifest::create(&tmp, max_id + 2, &snapshot, None)?.dir_sync_error {
                return Err(e);
            }
            publish(&tmp, dest)?;
            Ok(info)
        })();
        match res {
            Ok(mut info) => {
                info.duration_ms = started.elapsed().as_millis() as u64;
                Ok(info)
            }
            Err(e) => {
                let _ = std::fs::remove_dir_all(&tmp);
                Err(e)
            }
        }
    }

    /// Verifies all table files of the current version during use.
    pub fn verify_live(&self) -> VerifyReport {
        let version = lock(&self.inner.state).version.clone();
        let mut rep = VerifyReport::default();
        for (_, f) in version.all_files() {
            match f.table.verify() {
                Ok(c) => {
                    rep.tables += 1;
                    rep.blocks += c.blocks;
                    rep.entries += c.entries;
                    rep.bytes += c.bytes;
                }
                Err(e) => rep.errors.push(e),
            }
        }
        rep
    }
}

/// Verifies every checksum of a data directory (or a backup) that is not in use.
/// Err only when the verification cannot begin (the directory is locked or unreadable); damage that is found goes into `errors` of the report.
pub fn verify_dir(dir: &Path) -> Result<VerifyReport> {
    if !dir.is_dir() {
        return Err(Error::new("not_found", "err.dir_not_found", vec![("dir", dir.display().to_string())]));
    }
    let _lock = acquire_lock(dir)?;
    let mut rep = VerifyReport::default();
    let names = list_dir(dir)?;
    let st = match version::load_manifest(dir) {
        Ok(Some(st)) => st,
        Ok(None) => {
            if names.iter().any(|n| matches!(classify(n), FileKind::Sst(_) | FileKind::Wal(_))) {
                rep.errors.push(Error::corruption("err.corrupt.current", vec![("file", "CURRENT".to_string())]));
            } else {
                return Err(Error::new("not_found", "err.not_a_database", vec![("dir", dir.display().to_string())]));
            }
            return Ok(rep);
        }
        Err(e) => {
            rep.errors.push(e);
            return Ok(rep);
        }
    };
    rep.manifest_edits = st.edits as u64;

    // table files
    let mut by_level: Vec<Vec<&FileDesc>> = (0..version::NUM_LEVELS).map(|_| Vec::new()).collect();
    for d in &st.files {
        by_level[d.level].push(d);
        let checked = version::open_file(dir, d, None).and_then(|f| {
            let c = f.table.verify()?;
            match f.table.key_range()? {
                Some((lo, hi)) if lo == d.smallest && hi == d.largest => {}
                None if d.entries == 0 => {}
                _ => {
                    return Err(Error::corruption("err.corrupt.sst_content", vec![("file", sst_name(d.id)), ("detail", "key range differs from manifest".to_string())]));
                }
            }
            Ok(c)
        });
        match checked {
            Ok(c) => {
                rep.tables += 1;
                rep.blocks += c.blocks;
                rep.entries += c.entries;
                rep.bytes += c.bytes;
            }
            Err(e) => rep.errors.push(e),
        }
    }
    // within L1 and every level below, files must not overlap
    for (level, files) in by_level.iter_mut().enumerate().skip(1) {
        files.sort_by(|a, b| cmp_ikey(&a.smallest, &b.smallest));
        for w in files.windows(2) {
            if super::format::user_key(&w[0].largest) >= super::format::user_key(&w[1].smallest) {
                rep.errors.push(Error::corruption(
                    "err.corrupt.manifest",
                    vec![("file", version::manifest_name(st.manifest_number)), ("detail", format!("L{} files {} and {} overlap", level, w[0].id, w[1].id))],
                ));
            }
        }
    }

    // WAL
    let mut wals: Vec<u64> = names
        .iter()
        .filter_map(|n| match classify(n) {
            FileKind::Wal(x) if x >= st.log_number => Some(x),
            _ => None,
        })
        .collect();
    wals.sort();
    if !wals.contains(&st.log_number) {
        rep.errors.push(Error::corruption("err.corrupt.missing_file", vec![("file", wal_name(st.log_number))]));
    }
    let mut expected = st.last_seq + 1;
    for (i, number) in wals.iter().enumerate() {
        let mode = if i + 1 == wals.len() { TailMode::TornTail } else { TailMode::Strict };
        match read_log(&dir.join(wal_name(*number)), WAL_MAGIC, mode) {
            Ok(log) => {
                rep.wal_files += 1;
                rep.wal_torn_bytes += log.dropped;
                rep.bytes += log.data.len() as u64;
                for r in &log.records {
                    match WriteBatch::decode(&log.data[r.clone()]) {
                        Some((seq, ops)) if seq == expected => {
                            rep.wal_records += 1;
                            expected = seq + ops.len() as u64;
                        }
                        _ => {
                            rep.errors.push(Error::corruption("err.corrupt.wal_batch", vec![("file", wal_name(*number)), ("offset", r.start.to_string())]));
                            break;
                        }
                    }
                }
            }
            Err(e) => rep.errors.push(e),
        }
    }
    Ok(rep)
}

/// Restores a backup (or any sound data directory) to `dest` (which must not exist or must be empty).
/// The source is verified completely first; when that fails, nothing is restored.
pub fn restore(src: &Path, dest: &Path) -> Result<BackupInfo> {
    let started = std::time::Instant::now();
    ensure_empty_target(dest)?;
    let rep = verify_dir(src)?;
    if let Some(e) = rep.errors.first() {
        return Err(e.clone());
    }
    let _lock = acquire_lock(src)?;
    let tmp = partial_path(dest);
    let _ = std::fs::remove_dir_all(&tmp);
    if let Some(parent) = dest.parent() {
        if !parent.as_os_str().is_empty() {
            env::create_dir_all(parent).map_err(|e| Error::io(parent.display(), e))?;
        }
    }
    env::create_dir_all(&tmp).map_err(|e| Error::io(tmp.display(), e))?;
    let res = (|| -> Result<BackupInfo> {
        let mut info = BackupInfo { entries: rep.entries, ..Default::default() };
        for n in list_dir(src)? {
            let wanted = n == "CURRENT" || matches!(classify(&n), FileKind::Sst(_) | FileKind::Wal(_) | FileKind::Manifest(_));
            if wanted {
                info.bytes += copy_synced(&src.join(&n), &tmp.join(&n))?;
                info.files += 1;
            }
        }
        publish(&tmp, dest)?;
        Ok(info)
    })();
    match res {
        Ok(mut info) => {
            info.duration_ms = started.elapsed().as_millis() as u64;
            Ok(info)
        }
        Err(e) => {
            let _ = std::fs::remove_dir_all(&tmp);
            Err(e)
        }
    }
}
