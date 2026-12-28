//! Concurrency in the engine: snapshots stay consistent during concurrent writes, flushes, compactions and clearing.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use stratadb::engine::testutil::TempDir;
use stratadb::engine::{Db, Options, SyncPolicy, WriteBatch};
use stratadb::util::rng::Rng;

fn opts() -> Options {
    Options {
        memtable_size: 48 * 1024,
        block_size: 512,
        block_cache_bytes: 128 * 1024,
        sync: SyncPolicy::Never,
        target_file_size: 32 * 1024,
        level_base_bytes: 96 * 1024,
        level_multiplier: 4,
        ..Options::default()
    }
}

/// The writers keep an invariant with atomic batches: the values of the 8 keys of a group always add up to 0, and all of one batch carry the same generation.
/// The readers do lookups and scans on snapshots: the invariant holds in every one of them.
#[test]
fn snapshots_see_whole_batches_under_concurrent_flush_and_compaction() {
    let d = TempDir::new("eng-conc");
    let db = Arc::new(Db::open(d.path(), opts()).unwrap());
    let groups = 40u64;
    let stop = Arc::new(AtomicBool::new(false));
    let batches = Arc::new(AtomicU64::new(0));
    let mut hs = Vec::new();
    for w in 0..6u64 {
        let (db, stop, batches) = (db.clone(), stop.clone(), batches.clone());
        hs.push(std::thread::spawn(move || {
            let mut rng = Rng::new(w);
            let mut generation = 0u64;
            while !stop.load(Ordering::Relaxed) {
                // every writer has its own groups, so that no batch overwrites half of another one
                let g = w + 6 * rng.below(groups / 6);
                generation += 1;
                let mut b = WriteBatch::new();
                let mut sum = 0i64;
                for k in 0..8u64 {
                    let v = if k == 7 { -sum } else { rng.below(2000) as i64 - 1000 };
                    sum += v;
                    b.put(format!("g{g:03}:k{k}").as_bytes(), format!("{generation}:{v}:{}", "pad".repeat(rng.below(20) as usize)).as_bytes(), 0);
                }
                db.write(b).unwrap();
                batches.fetch_add(1, Ordering::Relaxed);
            }
        }));
    }
    let mut readers = Vec::new();
    for r in 0..4u64 {
        let (db, stop) = (db.clone(), stop.clone());
        readers.push(std::thread::spawn(move || {
            let mut rng = Rng::new(100 + r);
            let mut checks = 0u64;
            let parse = |v: &[u8]| -> (u64, i64) {
                let s = std::str::from_utf8(v).unwrap();
                let mut it = s.split(':');
                (it.next().unwrap().parse().unwrap(), it.next().unwrap().parse().unwrap())
            };
            while !stop.load(Ordering::Relaxed) {
                let snap = db.snapshot();
                if rng.chance(1, 2) {
                    // look up one group
                    let g = rng.below(groups / 6 * 6);
                    let mut vals = Vec::new();
                    for k in 0..8u64 {
                        if let Some(e) = snap.get(format!("g{g:03}:k{k}").as_bytes()).unwrap() {
                            vals.push(parse(&e.value));
                        }
                    }
                    assert!(vals.is_empty() || vals.len() == 8, "a snapshot shows only part of a batch ({} keys)", vals.len());
                    if vals.len() == 8 {
                        assert!(vals.iter().all(|v| v.0 == vals[0].0), "different generations in one batch: {vals:?}");
                        assert_eq!(vals.iter().map(|v| v.1).sum::<i64>(), 0);
                    }
                } else {
                    // scan everything
                    let mut it = snap.iter(b"g", Some(b"h"));
                    let mut cur: Option<(String, Vec<(u64, i64)>)> = None;
                    let check_group = |g: &(String, Vec<(u64, i64)>)| {
                        assert_eq!(g.1.len(), 8, "group {} is incomplete in the scan", g.0);
                        assert!(g.1.iter().all(|v| v.0 == g.1[0].0), "different generations in group {} of the scan", g.0);
                        assert_eq!(g.1.iter().map(|v| v.1).sum::<i64>(), 0);
                    };
                    while let Some((k, v, _)) = it.next().unwrap() {
                        let name = String::from_utf8(k[..4].to_vec()).unwrap();
                        match &mut cur {
                            Some(c) if c.0 == name => c.1.push(parse(&v)),
                            _ => {
                                if let Some(c) = cur.take() {
                                    check_group(&c);
                                }
                                cur = Some((name, vec![parse(&v)]));
                            }
                        }
                    }
                    if let Some(c) = cur {
                        check_group(&c);
                    }
                }
                checks += 1;
            }
            checks
        }));
    }
    // meanwhile flush, compact everything and back up again and again
    let out = TempDir::new("eng-conc-bk");
    for i in 0..12 {
        std::thread::sleep(std::time::Duration::from_millis(250));
        match i % 4 {
            0 => db.flush().unwrap(),
            1 => db.compact_all().unwrap(),
            2 => {
                let dest = out.path().join(format!("bk{i}"));
                db.backup(&dest).unwrap();
                // a backup is a consistent snapshot as well
                let b = Db::open(&dest, opts()).unwrap();
                let mut it = b.iter(b"g", Some(b"h"));
                let mut n = 0;
                let mut sum = 0i64;
                while let Some((_, v, _)) = it.next().unwrap() {
                    let s = String::from_utf8(v).unwrap();
                    sum += s.split(':').nth(1).unwrap().parse::<i64>().unwrap();
                    n += 1;
                }
                assert_eq!(n % 8, 0, "there is an incomplete batch in the backup");
                assert_eq!(sum, 0);
            }
            _ => {}
        }
    }
    stop.store(true, Ordering::Relaxed);
    for h in hs {
        h.join().unwrap();
    }
    let checks: u64 = readers.into_iter().map(|r| r.join().unwrap()).sum();
    // Only makes sure that it really ran many times at once. The Windows machines of GitHub are slow and do not reach 5000 batches
    assert!(batches.load(Ordering::Relaxed) > 1000 && checks > 500, "{} batches, {checks} checks", batches.load(Ordering::Relaxed));
    let st = db.stats();
    assert!(st.flushes > 5 && st.compactions > 2, "{st:?}");
    assert!(st.flush_error.is_none() && st.compaction_error.is_none());
    assert!(db.verify_live().ok());
}

/// Clearing (FLUSHDB) at the same time as writes, flushes and compactions: no deadlock, no error, and afterwards only the keys that were written later.
#[test]
fn clear_races_with_writes_flush_and_compaction() {
    let d = TempDir::new("eng-clear");
    let db = Arc::new(Db::open(d.path(), opts()).unwrap());
    let stop = Arc::new(AtomicBool::new(false));
    let mut hs = Vec::new();
    for w in 0..4u64 {
        let (db, stop) = (db.clone(), stop.clone());
        hs.push(std::thread::spawn(move || {
            let mut i = 0u64;
            while !stop.load(Ordering::Relaxed) {
                db.put(format!("w{w}:{:06}", i % 3000).as_bytes(), &[b'v'; 100]).unwrap();
                i += 1;
            }
        }));
    }
    for _ in 0..25 {
        std::thread::sleep(std::time::Duration::from_millis(60));
        db.clear().unwrap();
    }
    stop.store(true, Ordering::Relaxed);
    for h in hs {
        h.join().unwrap();
    }
    db.clear().unwrap();
    db.put(b"only", b"1").unwrap();
    db.flush().unwrap();
    db.compact_all().unwrap();
    let mut it = db.iter(b"", None);
    assert_eq!(it.next().unwrap().map(|x| x.0), Some(b"only".to_vec()));
    assert!(it.next().unwrap().is_none());
    drop(it);
    let st = db.stats();
    assert!(st.flush_error.is_none() && st.compaction_error.is_none() && st.fatal_error.is_none(), "{st:?}");
    drop(db);
    assert!(stratadb::engine::verify_dir(d.path()).unwrap().ok());
    // the old files left by the clearing have all been reclaimed
    let files = std::fs::read_dir(d.path()).unwrap().flatten().filter(|e| e.file_name().to_string_lossy().ends_with(".sst")).count();
    assert!(files <= 2, "{files} table files are left");
}
