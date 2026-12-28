//! Destructive tests: every kind of file in the data directory is cut short, gets flipped bits, or is deleted.
//! Opening and verifying must either report the damage or recover the right data: never a panic, never wrong data without a word.
//! I/O faults such as a full disk and a failing fsync are covered as well.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::atomic::Ordering;
use std::sync::Arc;
use stratadb::engine::env::Faults;
use stratadb::engine::testutil::TempDir;
use stratadb::engine::{verify_dir, Db, Options, SyncPolicy};
use stratadb::util::rng::Rng;

fn opts() -> Options {
    Options {
        memtable_size: 16 * 1024,
        block_size: 256,
        block_cache_bytes: 0,
        sync: SyncPolicy::Never,
        target_file_size: 8 * 1024,
        level_base_bytes: 24 * 1024,
        level_multiplier: 3,
        background_compaction: false,
        ..Options::default()
    }
}

/// Builds a specimen: SSTables on several levels, a manifest, and a WAL with data that has not been flushed.
/// Returns (the data in the SSTs, the sequence of writes that are only in the WAL).
type Pairs = Vec<(Vec<u8>, Vec<u8>)>;

fn build_sample(dir: &Path) -> (BTreeMap<Vec<u8>, Vec<u8>>, Pairs) {
    let db = Db::open(dir, opts()).unwrap();
    let mut base = BTreeMap::new();
    let mut rng = Rng::new(1);
    for round in 0..3 {
        for i in 0..400u32 {
            let k = format!("base{:04}", (i * 7 + round * 131) % 600).into_bytes();
            let v = rng.bytes(20 + (i % 40) as usize);
            db.put(&k, &v).unwrap();
            base.insert(k, v);
        }
        db.flush().unwrap();
        db.compact_once().unwrap();
    }
    for i in 0..50u32 {
        let k = format!("base{:04}", i * 3).into_bytes();
        db.delete(&k).unwrap();
        base.remove(&k);
    }
    db.flush().unwrap();
    // these exist only in the WAL
    let mut wal_writes = Vec::new();
    for i in 0..60u32 {
        let k = format!("wal{:03}", i).into_bytes();
        let v = format!("wal-value-{i}").into_bytes();
        db.put(&k, &v).unwrap();
        wal_writes.push((k, v));
    }
    assert!(db.stats().sst_files >= 2);
    drop(db);
    (base, wal_writes)
}

fn copy_dir(from: &Path, to: &Path) {
    let _ = std::fs::remove_dir_all(to);
    std::fs::create_dir_all(to).unwrap();
    for e in std::fs::read_dir(from).unwrap() {
        let e = e.unwrap();
        std::fs::copy(e.path(), to.join(e.file_name())).unwrap();
    }
}

#[derive(Debug, PartialEq)]
enum Outcome {
    /// Opening fails and reports damage.
    Rejected,
    /// It opens and the data is entirely right.
    Intact,
    /// It opens, the SST data is right, and only the first n writes come back from the WAL (its end was half written).
    WalPrefix(usize),
    /// It opens, but damage is reported while reading (no wrong data was returned).
    ReadError,
}

/// Opens a damaged directory and checks it. Wrong data without a word is a panic here.
fn check(dir: &Path, base: &BTreeMap<Vec<u8>, Vec<u8>>, wal: &[(Vec<u8>, Vec<u8>)], what: &str) -> Outcome {
    let db = match Db::open(dir, opts()) {
        Ok(db) => db,
        Err(e) => {
            assert!(e.is_corruption(), "{what}: it did not open, but the error is not about damage: {e} ({})", e.code);
            return Outcome::Rejected;
        }
    };
    let mut read_error = false;
    // point lookups
    for (k, v) in base.iter() {
        match db.get(k) {
            Ok(Some(got)) => assert_eq!(&got, v, "{what}: the value of key {:?} was changed silently", String::from_utf8_lossy(k)),
            Ok(None) => panic!("{what}: key {:?} was lost silently", String::from_utf8_lossy(k)),
            Err(e) => {
                assert!(e.is_corruption(), "{what}: {e}");
                read_error = true;
            }
        }
    }
    // scan everything
    let mut it = db.iter(b"", None);
    let mut scanned: Vec<(Vec<u8>, Vec<u8>)> = Vec::new();
    loop {
        match it.next() {
            Ok(Some((k, v, _))) => scanned.push((k, v)),
            Ok(None) => break,
            Err(e) => {
                assert!(e.is_corruption(), "{what}: {e}");
                read_error = true;
                break;
            }
        }
    }
    drop(it);
    if read_error {
        // what a scan returns before it reports an error must be right too
        for (k, v) in &scanned {
            let expect = base.get(k).or_else(|| wal.iter().find(|(wk, _)| wk == k).map(|(_, v)| v));
            assert_eq!(expect, Some(v), "{what}: the scan returned wrong data");
        }
        return Outcome::ReadError;
    }
    let got_base: Vec<_> = scanned.iter().filter(|(k, _)| k.starts_with(b"base")).cloned().collect();
    let want_base: Vec<_> = base.iter().map(|(k, v)| (k.clone(), v.clone())).collect();
    assert_eq!(got_base.len(), want_base.len(), "{what}: wrong number of keys in the SST data");
    assert_eq!(got_base, want_base, "{what}: the SST data differs");
    let got_wal: Vec<_> = scanned.iter().filter(|(k, _)| k.starts_with(b"wal")).cloned().collect();
    assert!(got_wal.len() <= wal.len(), "{what}");
    assert_eq!(&got_wal[..], &wal[..got_wal.len()], "{what}: what comes back from the WAL must be a prefix of the history of writes");
    if got_wal.len() == wal.len() {
        Outcome::Intact
    } else {
        Outcome::WalPrefix(got_wal.len())
    }
}

fn files_of(dir: &Path, pred: impl Fn(&str) -> bool) -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = std::fs::read_dir(dir).unwrap().flatten().map(|e| e.path()).filter(|p| pred(&p.file_name().unwrap().to_string_lossy())).collect();
    v.sort();
    v
}

fn offsets(len: usize, dense_step: usize) -> Vec<usize> {
    let mut v: Vec<usize> = (0..len).step_by(dense_step).collect();
    v.extend((0..len.min(40)).chain(len.saturating_sub(80)..len));
    v.sort();
    v.dedup();
    v
}

#[test]
fn sample_is_healthy() {
    let d = TempDir::new("corrupt-sample");
    let (base, wal) = build_sample(d.path());
    let rep = verify_dir(d.path()).unwrap();
    assert!(rep.ok(), "{:?}", rep.errors);
    assert_eq!(rep.wal_records, 60);
    assert!(rep.tables >= 2);
    assert_eq!(check(d.path(), &base, &wal, "undamaged"), Outcome::Intact);
}

#[test]
fn sstable_truncation_and_bit_flips() {
    let d = TempDir::new("corrupt-sst");
    let work = TempDir::new("corrupt-sst-work");
    let (base, wal) = build_sample(d.path());
    let ssts = files_of(d.path(), |n| n.ends_with(".sst"));
    assert!(ssts.len() >= 2);
    let mut rng = Rng::new(42);
    let mut rejected = 0;
    let mut read_errors = 0;
    for sst in &ssts {
        let name = sst.file_name().unwrap();
        let bytes = std::fs::read(sst).unwrap();
        // cut short: the size differs from the manifest, or the footer is incomplete -> opening must be refused
        for cut in offsets(bytes.len(), bytes.len() / 12 + 1) {
            copy_dir(d.path(), work.path());
            std::fs::write(work.path().join(name), &bytes[..cut]).unwrap();
            assert!(!verify_dir(work.path()).unwrap().ok(), "verify should notice that {name:?} was cut to {cut}");
            assert_eq!(check(work.path(), &base, &wal, &format!("{name:?} cut to {cut}")), Outcome::Rejected);
        }
        // flipped bits
        for pos in offsets(bytes.len(), bytes.len() / 25 + 1) {
            copy_dir(d.path(), work.path());
            let mut m = bytes.clone();
            m[pos] ^= 1 << rng.below(8);
            std::fs::write(work.path().join(name), &m).unwrap();
            let rep = verify_dir(work.path()).unwrap();
            assert!(!rep.ok(), "verify should notice the flipped bit of {name:?} at {pos}");
            assert!(rep.errors.iter().all(|e| e.is_corruption()));
            match check(work.path(), &base, &wal, &format!("{name:?} flipped at {pos}")) {
                Outcome::Rejected => rejected += 1,
                Outcome::ReadError => read_errors += 1,
                o => panic!("{name:?} flipped at {pos} was not noticed: {o:?}"),
            }
        }
        // deleted
        copy_dir(d.path(), work.path());
        std::fs::remove_file(work.path().join(name)).unwrap();
        assert!(!verify_dir(work.path()).unwrap().ok());
        assert_eq!(check(work.path(), &base, &wal, &format!("{name:?} deleted")), Outcome::Rejected);
        // replaced by another valid SST (other size / other content)
        let other = ssts.iter().find(|p| *p != sst).unwrap();
        copy_dir(d.path(), work.path());
        std::fs::copy(other, work.path().join(name)).unwrap();
        assert!(!verify_dir(work.path()).unwrap().ok(), "verify should notice that {name:?} was replaced by another file");
    }
    assert!(rejected > 0 && read_errors > 0, "both ways of finding out should occur: {rejected} when opening, {read_errors} when reading");
}

#[test]
fn wal_truncation_and_bit_flips() {
    let d = TempDir::new("corrupt-wal");
    let work = TempDir::new("corrupt-wal-work");
    let (base, wal) = build_sample(d.path());
    let wals = files_of(d.path(), |n| n.ends_with(".wal"));
    assert_eq!(wals.len(), 1);
    let name = wals[0].file_name().unwrap().to_owned();
    let bytes = std::fs::read(&wals[0]).unwrap();
    // the offset at which each record begins
    let mut bounds = vec![16usize];
    while *bounds.last().unwrap() < bytes.len() {
        let o = *bounds.last().unwrap();
        let len = u32::from_le_bytes([bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3]]) as usize;
        bounds.push(o + 12 + len);
    }
    assert_eq!(bounds.len(), 61);

    // cut at every single byte: what comes back is always the prefix of complete records before the cut
    for cut in 0..bytes.len() {
        copy_dir(d.path(), work.path());
        std::fs::write(work.path().join(&name), &bytes[..cut]).unwrap();
        let complete = bounds.iter().filter(|b| **b <= cut).count().saturating_sub(1);
        if cut % 97 == 0 {
            // verify first, then open (opening replays the WAL and replaces it by a new one)
            let rep = verify_dir(work.path()).unwrap();
            assert!(rep.ok(), "a half-written end is no damage: {:?}", rep.errors);
            assert_eq!(rep.wal_records as usize, complete);
        }
        let out = check(work.path(), &base, &wal, &format!("WAL cut to {cut}"));
        let expect = if complete == wal.len() { Outcome::Intact } else { Outcome::WalPrefix(complete) };
        assert_eq!(out, expect, "WAL cut to {cut}");
    }
    // flip one bit in every byte
    let mut rng = Rng::new(9);
    let last_start = bounds[bounds.len() - 2];
    for pos in 0..bytes.len() {
        copy_dir(d.path(), work.path());
        let mut m = bytes.clone();
        m[pos] ^= 1 << rng.below(8);
        std::fs::write(work.path().join(&name), &m).unwrap();
        match check(work.path(), &base, &wal, &format!("WAL flipped at {pos}")) {
            Outcome::Rejected => {
                let rep = verify_dir(work.path()).unwrap();
                assert!(!rep.ok() && rep.errors.iter().all(|e| e.is_corruption()));
            }
            // only damage to the payload of the last record (or its checksum) may be dropped as half written
            Outcome::WalPrefix(n) => {
                assert_eq!(n, wal.len() - 1, "WAL flipped at {pos}");
                assert!(pos >= last_start + 8, "damage in the middle of the WAL (offset {pos}) was accepted silently");
            }
            o => panic!("WAL flipped at {pos}: {o:?}"),
        }
    }
    // the WAL is deleted: the log that the manifest names is gone, so it must refuse (anything else would lose data silently)
    copy_dir(d.path(), work.path());
    std::fs::remove_file(work.path().join(&name)).unwrap();
    assert_eq!(check(work.path(), &base, &wal, "WAL deleted"), Outcome::Rejected);
    assert!(!verify_dir(work.path()).unwrap().ok());

    // salvage mode: damage in the middle does not stop the opening, everything before it is kept
    copy_dir(d.path(), work.path());
    let mut m = bytes.clone();
    let mid = bounds[30] + 14;
    m[mid] ^= 0x40;
    std::fs::write(work.path().join(&name), &m).unwrap();
    assert!(Db::open(work.path(), opts()).err().unwrap().is_corruption());
    let mut o = opts();
    o.salvage_wal = true;
    let db = Db::open(work.path(), o).unwrap();
    assert!(db.recovery_info().salvaged);
    assert!(db.recovery_info().wal_dropped_bytes > 0);
    drop(db);
    assert_eq!(check(work.path(), &base, &wal, "after the salvage"), Outcome::WalPrefix(30));
}

#[test]
fn wal_record_removed_from_the_middle_is_detected() {
    let d = TempDir::new("corrupt-wal-gap");
    let (base, wal) = build_sample(d.path());
    let path = files_of(d.path(), |n| n.ends_with(".wal")).remove(0);
    let bytes = std::fs::read(&path).unwrap();
    // remove record 10 as a whole: every record still has a right checksum, and only the gap in the sequence numbers shows it
    let mut o = 16usize;
    for _ in 0..10 {
        o += 12 + u32::from_le_bytes([bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3]]) as usize;
    }
    let len = 12 + u32::from_le_bytes([bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3]]) as usize;
    let mut m = bytes[..o].to_vec();
    m.extend_from_slice(&bytes[o + len..]);
    std::fs::write(&path, &m).unwrap();
    assert!(!verify_dir(d.path()).unwrap().ok());
    assert_eq!(check(d.path(), &base, &wal, "a record missing in the middle of the WAL"), Outcome::Rejected);
}

#[test]
fn manifest_and_current_damage() {
    let d = TempDir::new("corrupt-manifest");
    let work = TempDir::new("corrupt-manifest-work");
    let (base, wal) = build_sample(d.path());
    let manifest = files_of(d.path(), |n| n.starts_with("MANIFEST-")).remove(0);
    let name = manifest.file_name().unwrap().to_owned();
    let bytes = std::fs::read(&manifest).unwrap();
    let mut rng = Rng::new(5);
    let mut intact = 0;
    let mut rejected = 0;
    // cut short: either it is refused, or the data is complete (only the last, unimportant record is gone). It must not go back to an old state silently.
    for cut in 0..bytes.len() {
        copy_dir(d.path(), work.path());
        std::fs::write(work.path().join(&name), &bytes[..cut]).unwrap();
        match check(work.path(), &base, &wal, &format!("manifest cut to {cut}")) {
            Outcome::Rejected => rejected += 1,
            Outcome::Intact => intact += 1,
            o => panic!("manifest cut to {cut}: {o:?}"),
        }
    }
    assert!(rejected > intact, "most cuts should be refused (refused {rejected}, intact {intact})");
    // flipped bits
    for pos in 0..bytes.len() {
        copy_dir(d.path(), work.path());
        let mut m = bytes.clone();
        m[pos] ^= 1 << rng.below(8);
        std::fs::write(work.path().join(&name), &m).unwrap();
        match check(work.path(), &base, &wal, &format!("manifest flipped at {pos}")) {
            Outcome::Rejected | Outcome::Intact => {}
            o => panic!("manifest flipped at {pos}: {o:?}"),
        }
    }
    // the manifest deleted, CURRENT deleted / cut short / overwritten with garbage
    copy_dir(d.path(), work.path());
    std::fs::remove_file(work.path().join(&name)).unwrap();
    assert_eq!(check(work.path(), &base, &wal, "manifest deleted"), Outcome::Rejected);
    copy_dir(d.path(), work.path());
    std::fs::remove_file(work.path().join("CURRENT")).unwrap();
    assert_eq!(check(work.path(), &base, &wal, "CURRENT deleted"), Outcome::Rejected);
    assert!(!verify_dir(work.path()).unwrap().ok());
    let current = std::fs::read(d.path().join("CURRENT")).unwrap();
    for cut in 0..current.len() {
        copy_dir(d.path(), work.path());
        std::fs::write(work.path().join("CURRENT"), &current[..cut]).unwrap();
        assert_eq!(check(work.path(), &base, &wal, &format!("CURRENT cut to {cut}")), Outcome::Rejected);
    }
    for pos in 0..current.len() {
        for bit in 0..8 {
            copy_dir(d.path(), work.path());
            let mut m = current.clone();
            m[pos] ^= 1 << bit;
            std::fs::write(work.path().join("CURRENT"), &m).unwrap();
            assert_eq!(check(work.path(), &base, &wal, &format!("CURRENT flipped at {pos}:{bit}")), Outcome::Rejected);
        }
    }
}

#[test]
fn garbage_and_foreign_files_do_not_confuse_open() {
    let d = TempDir::new("corrupt-foreign");
    let (base, wal) = build_sample(d.path());
    // unrelated files, a temporary file left by a crash, an orphaned table file (with garbage in it)
    std::fs::write(d.path().join("notes.txt"), b"hello").unwrap();
    std::fs::write(d.path().join("CURRENT.tmp"), b"junk").unwrap();
    std::fs::write(d.path().join("999999.sst"), b"this is not a table").unwrap();
    std::fs::create_dir(d.path().join("subdir")).unwrap();
    assert_eq!(check(d.path(), &base, &wal, "unrelated files added"), Outcome::Intact);
    assert!(d.path().join("notes.txt").exists(), "an unknown file must not be deleted");
    // regression: once a file with number 999999 was there, new numbers have 7 digits, and reopening must not take CURRENT for damaged
    assert!(!d.path().join("999999.sst").exists(), "the orphaned table file should be cleaned up");
    assert!(!d.path().join("CURRENT.tmp").exists());
    // a new file number must be larger than any number ever seen, and writing must still work afterwards
    let db = Db::open(d.path(), opts()).unwrap();
    for i in 0..2000u32 {
        db.put(format!("more{i}").as_bytes(), &[1u8; 30]).unwrap();
    }
    db.flush().unwrap();
    drop(db);
    assert!(verify_dir(d.path()).unwrap().ok());

    // a directory that is empty, and one with nothing but garbage
    let e = TempDir::new("corrupt-empty");
    assert_eq!(verify_dir(e.path()).unwrap_err().code, "not_found");
    assert_eq!(verify_dir(&e.path().join("nope")).unwrap_err().code, "not_found");
    std::fs::write(e.path().join("000001.sst"), b"junk").unwrap();
    assert!(Db::open(e.path(), opts()).err().unwrap().is_corruption(), "data files but no CURRENT: this must not be taken for a new database");
}

#[test]
fn disk_full_during_writes_loses_nothing_acknowledged() {
    let d = TempDir::new("fault-full");
    let faults = Arc::new(Faults::default());
    let mut o = opts();
    o.faults = Some(faults.clone());
    o.background_compaction = true;
    let db = Db::open(d.path(), o.clone()).unwrap();
    let mut acked: BTreeMap<Vec<u8>, Vec<u8>> = BTreeMap::new();
    let mut rng = Rng::new(77);
    let mut failures = 0;
    for round in 0..40 {
        // every round has a random budget for writing; when it is used up, every write (WAL, flush, compaction, manifest) fails
        faults.write_budget.store(rng.range(200, 30_000) as i64, Ordering::SeqCst);
        for i in 0..400u32 {
            let k = format!("k{:05}", rng.below(3000)).into_bytes();
            let v = rng.bytes(10 + (i % 50) as usize);
            match db.put(&k, &v) {
                Ok(()) => {
                    acked.insert(k, v);
                }
                Err(e) => {
                    failures += 1;
                    assert!(e.code == "io" || e.code == "readonly", "round {round}: unexpected error {e} ({})", e.code);
                }
            }
        }
        // there is space on the disk again
        faults.write_budget.store(-1, Ordering::SeqCst);
        // wait until the background tasks have recovered from the error
        for _ in 0..600 {
            let st = db.stats();
            if st.flush_error.is_none() && st.imm_bytes == 0 {
                break;
            }
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        assert!(db.stats().fatal_error.is_none(), "a full disk should not cause an unrecoverable error: {:?}", db.stats().fatal_error);
        // no confirmed write is missing, and no refused write took effect (the values are the confirmed ones)
        for (k, v) in &acked {
            assert_eq!(db.get(k).unwrap().as_ref(), Some(v), "round {round}");
        }
    }
    assert!(failures > 100, "the fault injection should really make writes fail ({failures} did)");
    db.put(b"after-recovery", b"ok").unwrap();
    acked.insert(b"after-recovery".to_vec(), b"ok".to_vec());
    drop(db);
    // still complete after a restart, and every checksum is right
    let rep = verify_dir(d.path()).unwrap();
    assert!(rep.ok(), "{:?}", rep.errors);
    o.faults = None;
    let db = Db::open(d.path(), o).unwrap();
    let mut it = db.iter(b"", None);
    let mut all = BTreeMap::new();
    while let Some((k, v, _)) = it.next().unwrap() {
        all.insert(k, v);
    }
    assert_eq!(all, acked);
}

#[test]
fn fsync_failure_makes_database_read_only_instead_of_lying() {
    let d = TempDir::new("fault-fsync");
    let faults = Arc::new(Faults::default());
    let mut o = opts();
    o.faults = Some(faults.clone());
    o.sync = SyncPolicy::Always;
    let db = Db::open(d.path(), o.clone()).unwrap();
    db.put(b"durable", b"1").unwrap();
    faults.fail_sync.store(true, Ordering::SeqCst);
    assert!(db.put(b"lost?", b"2").is_err(), "a write whose fsync failed must not be confirmed");
    faults.fail_sync.store(false, Ordering::SeqCst);
    // after a failed fsync the kernel may have dropped the dirty pages: nobody may pretend that later writes are safe
    let e = db.put(b"later", b"3").unwrap_err();
    assert_eq!(e.code, "readonly");
    assert!(db.stats().fatal_error.is_some());
    // reading still works
    assert_eq!(db.get(b"durable").unwrap().as_deref(), Some(&b"1"[..]));
    drop(db);
    o.faults = None;
    let db = Db::open(d.path(), o).unwrap();
    assert_eq!(db.get(b"durable").unwrap().as_deref(), Some(&b"1"[..]));
    assert!(db.get(b"later").unwrap().is_none());
    db.put(b"works-again", b"4").unwrap();
}

#[test]
fn open_fails_cleanly_on_unusable_paths() {
    let d = TempDir::new("fault-path");
    // an ordinary file stands in the middle of the path
    let file = d.path().join("plainfile");
    std::fs::write(&file, b"x").unwrap();
    let e = Db::open(&file.join("db"), opts()).err().unwrap();
    assert_eq!(e.code, "io");
    let e = Db::open(&file, opts()).err().unwrap();
    assert_eq!(e.code, "io");
    // a backup to a place that cannot be created
    let db = Db::open(&d.path().join("db"), opts()).unwrap();
    db.put(b"a", b"1").unwrap();
    assert_eq!(db.backup(&file.join("bk")).unwrap_err().code, "io");
    assert_eq!(db.get(b"a").unwrap().as_deref(), Some(&b"1"[..]));
    // a read-only directory (root is not bound by permissions: skipped then)
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let ro = d.path().join("readonly");
        std::fs::create_dir(&ro).unwrap();
        std::fs::set_permissions(&ro, std::fs::Permissions::from_mode(0o500)).unwrap();
        let probe = std::fs::write(ro.join("probe"), b"x");
        if probe.is_err() {
            let e = Db::open(&ro, opts()).err().unwrap();
            assert_eq!(e.code, "io");
        } else {
            eprintln!("running as root: the check of a read-only directory is skipped");
        }
        std::fs::set_permissions(&ro, std::fs::Permissions::from_mode(0o700)).unwrap();
    }
}
