//! The storage engine: an LSM tree.
//!
//! A write is appended to the WAL first and then goes into the memtable. A full memtable is frozen and flushed to an SSTable in L0;
//! a background thread merges the levels (leveled compaction) and drops overwritten versions, tombstones and expired keys.

pub mod backup;
pub mod batch;
pub mod bloom;
pub mod cache;
pub mod compaction;
pub mod db;
pub mod env;
pub mod format;
pub mod iter;
pub mod logfile;
pub mod memtable;
pub mod sstable;
#[doc(hidden)]
pub mod testutil;
pub mod version;
pub mod wal;

pub use backup::{restore, verify_dir, BackupInfo, VerifyReport};
pub use batch::WriteBatch;
pub use db::{Db, DbIter, DbStats, Entry, Item, LevelStats, Options, RecoveryInfo, ScanFn, Snapshot, SyncPolicy, Txn};
