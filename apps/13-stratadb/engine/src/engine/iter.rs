//! Internal iterators: one interface, k-way merge, chaining within a level, iteration over a memtable.

use super::format::{cmp_ikey, pack, split_ikey};
use super::memtable::MemTable;
use super::sstable::{Table, TableIter};
use crate::error::Result;
use std::cmp::Ordering;
use std::sync::Arc;

/// Yields (internal key, encoded value) in the order of the internal keys.
pub trait InternalIter: Send {
    fn seek_to_first(&mut self) -> Result<()>;
    /// Moves to the first record with an internal key >= target.
    fn seek(&mut self, target: &[u8]) -> Result<()>;
    fn valid(&self) -> bool;
    fn key(&self) -> &[u8];
    fn value(&self) -> &[u8];
    fn next(&mut self) -> Result<()>;
}

/// Iterates over a memtable: it copies in batches and holds no lock in between, so it does not block writes.
pub struct MemIter {
    mem: Arc<MemTable>,
    buf: Vec<(Vec<u8>, Vec<u8>)>,
    pos: usize,
    exhausted: bool,
}

const MEM_BATCH: usize = 128;

impl MemIter {
    pub fn new(mem: Arc<MemTable>) -> MemIter {
        MemIter { mem, buf: Vec::new(), pos: 0, exhausted: true }
    }

    fn refill_after_last(&mut self) {
        let last = match self.buf.last() {
            Some((k, _)) => k.clone(),
            None => {
                self.exhausted = true;
                return;
            }
        };
        let (u, s, k) = split_ikey(&last);
        self.buf.clear();
        self.pos = 0;
        self.mem.fetch(Some((u, !pack(s, k))), true, MEM_BATCH, &mut self.buf);
        self.exhausted = self.buf.len() < MEM_BATCH;
    }
}

impl InternalIter for MemIter {
    fn seek_to_first(&mut self) -> Result<()> {
        self.buf.clear();
        self.pos = 0;
        self.mem.fetch(None, false, MEM_BATCH, &mut self.buf);
        self.exhausted = self.buf.len() < MEM_BATCH;
        Ok(())
    }

    fn seek(&mut self, target: &[u8]) -> Result<()> {
        let (u, s, k) = split_ikey(target);
        self.buf.clear();
        self.pos = 0;
        self.mem.fetch(Some((u, !pack(s, k))), false, MEM_BATCH, &mut self.buf);
        self.exhausted = self.buf.len() < MEM_BATCH;
        Ok(())
    }

    fn valid(&self) -> bool {
        self.pos < self.buf.len()
    }

    fn key(&self) -> &[u8] {
        &self.buf[self.pos].0
    }

    fn value(&self) -> &[u8] {
        &self.buf[self.pos].1
    }

    fn next(&mut self) -> Result<()> {
        self.pos += 1;
        if self.pos >= self.buf.len() && !self.exhausted {
            self.refill_after_last();
        }
        Ok(())
    }
}

/// Iterates over a level: its files are sorted and do not overlap, so they are read one after the other.
pub struct LevelIter {
    files: Vec<(Vec<u8>, Arc<Table>)>, // (the largest internal key of the file, table)
    idx: usize,
    cur: Option<TableIter>,
    fill_cache: bool,
}

impl LevelIter {
    pub fn new(files: Vec<(Vec<u8>, Arc<Table>)>, fill_cache: bool) -> LevelIter {
        LevelIter { files, idx: 0, cur: None, fill_cache }
    }

    fn open(&mut self, idx: usize) {
        self.idx = idx;
        self.cur = self.files.get(idx).map(|(_, t)| TableIter::new(t.clone(), self.fill_cache));
    }

    fn skip_exhausted(&mut self) -> Result<()> {
        while let Some(c) = &self.cur {
            if c.valid() {
                break;
            }
            let next = self.idx + 1;
            self.open(next);
            if let Some(c) = &mut self.cur {
                c.seek_to_first()?;
            }
        }
        Ok(())
    }
}

impl InternalIter for LevelIter {
    fn seek_to_first(&mut self) -> Result<()> {
        self.open(0);
        if let Some(c) = &mut self.cur {
            c.seek_to_first()?;
        }
        self.skip_exhausted()
    }

    fn seek(&mut self, target: &[u8]) -> Result<()> {
        let idx = self.files.partition_point(|(largest, _)| cmp_ikey(largest, target) == Ordering::Less);
        self.open(idx);
        if let Some(c) = &mut self.cur {
            c.seek(target)?;
        }
        self.skip_exhausted()
    }

    fn valid(&self) -> bool {
        self.cur.as_ref().map(|c| c.valid()).unwrap_or(false)
    }

    fn key(&self) -> &[u8] {
        self.cur.as_ref().map(|c| c.key()).unwrap_or(&[])
    }

    fn value(&self) -> &[u8] {
        self.cur.as_ref().map(|c| c.value()).unwrap_or(&[])
    }

    fn next(&mut self) -> Result<()> {
        if let Some(c) = &mut self.cur {
            c.next()?;
        }
        self.skip_exhausted()
    }
}

/// K-way merge. There are few sources (memtables, L0 files, one per level), so a linear search for the smallest is enough.
/// Internal keys are unique (sequence numbers are), so ties need no handling.
pub struct MergingIter {
    children: Vec<Box<dyn InternalIter>>,
    cur: Option<usize>,
}

impl MergingIter {
    pub fn new(children: Vec<Box<dyn InternalIter>>) -> MergingIter {
        MergingIter { children, cur: None }
    }

    fn find_smallest(&mut self) {
        let mut best: Option<usize> = None;
        for (i, c) in self.children.iter().enumerate() {
            if !c.valid() {
                continue;
            }
            best = match best {
                None => Some(i),
                Some(b) => {
                    if cmp_ikey(c.key(), self.children[b].key()) == Ordering::Less {
                        Some(i)
                    } else {
                        Some(b)
                    }
                }
            };
        }
        self.cur = best;
    }
}

impl InternalIter for MergingIter {
    fn seek_to_first(&mut self) -> Result<()> {
        for c in &mut self.children {
            c.seek_to_first()?;
        }
        self.find_smallest();
        Ok(())
    }

    fn seek(&mut self, target: &[u8]) -> Result<()> {
        for c in &mut self.children {
            c.seek(target)?;
        }
        self.find_smallest();
        Ok(())
    }

    fn valid(&self) -> bool {
        self.cur.is_some()
    }

    fn key(&self) -> &[u8] {
        self.cur.map(|i| self.children[i].key()).unwrap_or(&[])
    }

    fn value(&self) -> &[u8] {
        self.cur.map(|i| self.children[i].value()).unwrap_or(&[])
    }

    fn next(&mut self) -> Result<()> {
        if let Some(i) = self.cur {
            self.children[i].next()?;
            self.find_smallest();
        }
        Ok(())
    }
}

/// For tests: an iterator over a Vec.
pub struct VecIter {
    items: Vec<(Vec<u8>, Vec<u8>)>,
    pos: usize,
}

impl VecIter {
    pub fn new(mut items: Vec<(Vec<u8>, Vec<u8>)>) -> VecIter {
        items.sort_by(|a, b| cmp_ikey(&a.0, &b.0));
        let pos = items.len();
        VecIter { items, pos }
    }
}

impl InternalIter for VecIter {
    fn seek_to_first(&mut self) -> Result<()> {
        self.pos = 0;
        Ok(())
    }
    fn seek(&mut self, target: &[u8]) -> Result<()> {
        self.pos = self.items.partition_point(|(k, _)| cmp_ikey(k, target) == Ordering::Less);
        Ok(())
    }
    fn valid(&self) -> bool {
        self.pos < self.items.len()
    }
    fn key(&self) -> &[u8] {
        &self.items[self.pos].0
    }
    fn value(&self) -> &[u8] {
        &self.items[self.pos].1
    }
    fn next(&mut self) -> Result<()> {
        self.pos += 1;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::engine::format::{encode_value, make_ikey, seek_ikey, KIND_PUT};
    use crate::util::rng::Rng;

    #[test]
    fn merge_matches_sorted_union() {
        let mut rng = Rng::new(5);
        for round in 0..50 {
            let sources = 1 + rng.below(6) as usize;
            let mut all = Vec::new();
            let mut children: Vec<Box<dyn InternalIter>> = Vec::new();
            let mut seq = 1u64;
            for _ in 0..sources {
                let mut items = Vec::new();
                for _ in 0..rng.below(40) {
                    let k = make_ikey(format!("k{:02}", rng.below(30)).as_bytes(), seq, KIND_PUT);
                    seq += 1;
                    items.push((k, encode_value(0, b"v")));
                }
                all.extend(items.clone());
                children.push(Box::new(VecIter::new(items)));
            }
            all.sort_by(|a, b| cmp_ikey(&a.0, &b.0));
            let mut m = MergingIter::new(children);
            m.seek_to_first().unwrap();
            let mut got = Vec::new();
            while m.valid() {
                got.push((m.key().to_vec(), m.value().to_vec()));
                m.next().unwrap();
            }
            assert_eq!(got, all, "round {round}");
            // seek to random positions
            let target = seek_ikey(format!("k{:02}", rng.below(32)).as_bytes(), rng.below(seq + 1));
            m.seek(&target).unwrap();
            let expect = all.iter().find(|(k, _)| cmp_ikey(k, &target) != Ordering::Less);
            assert_eq!(m.valid(), expect.is_some());
            if let Some((k, _)) = expect {
                assert_eq!(m.key(), &k[..]);
            }
        }
    }

    #[test]
    fn mem_iter_sees_all_entries_across_batches_and_concurrent_inserts() {
        let mem = Arc::new(MemTable::new(1));
        for i in 0..1000u64 {
            mem.put(format!("k{:04}", i).as_bytes(), i + 1, encode_value(0, b"v"));
        }
        let mut it = MemIter::new(mem.clone());
        it.seek_to_first().unwrap();
        let mut n = 0;
        while it.valid() {
            if n == 300 {
                // insert while iterating: a new record after the current position may be seen, one before it must not upset the order
                mem.put(b"k0000a", 5000, encode_value(0, b"late"));
                mem.put(b"k0999z", 5001, encode_value(0, b"late"));
            }
            n += 1;
            it.next().unwrap();
        }
        assert_eq!(n, 1001);
        it.seek(&seek_ikey(b"k0500", u64::MAX >> 8)).unwrap();
        assert_eq!(split_ikey(it.key()).0, b"k0500");
    }
}
