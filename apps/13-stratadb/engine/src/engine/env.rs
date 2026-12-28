//! A thin layer over file writes: the same permissions everywhere, fsync of directories, and fault injection for the tests.

use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU64, Ordering};
use std::sync::Arc;

/// Fault injection: imitates a full disk and a failing fsync. Never switched on in production.
#[derive(Debug)]
pub struct Faults {
    /// Bytes that may still be written; negative means no limit. When they are used up, a write is done only in part and fails (like a half-finished write).
    pub write_budget: AtomicI64,
    /// When true, fsync fails.
    pub fail_sync: AtomicBool,
    pub failed_writes: AtomicU64,
}

impl Default for Faults {
    fn default() -> Self {
        Faults { write_budget: AtomicI64::new(-1), fail_sync: AtomicBool::new(false), failed_writes: AtomicU64::new(0) }
    }
}

impl Faults {
    pub fn check_sync(f: &Option<Arc<Faults>>) -> io::Result<()> {
        if let Some(f) = f {
            if f.fail_sync.load(Ordering::SeqCst) {
                return Err(io::Error::other("injected fsync failure"));
            }
        }
        Ok(())
    }
}

pub struct WFile {
    file: File,
    path: PathBuf,
    faults: Option<Arc<Faults>>,
    len: u64,
}

impl WFile {
    /// Creates a file (fails when it exists) with permissions 0600, for appending.
    pub fn create(path: &Path, faults: Option<Arc<Faults>>) -> io::Result<WFile> {
        let mut how = OpenOptions::new();
        how.create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            how.append(true).mode(0o600);
        }
        // Windows: a handle opened for appending lacks FILE_WRITE_DATA and set_len would fail, so this opens for normal writing and the file pointer keeps to the end
        #[cfg(not(unix))]
        how.write(true);
        let file = how.open(path)?;
        Ok(WFile { file, path: path.to_path_buf(), faults, len: 0 })
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    pub fn len(&self) -> u64 {
        self.len
    }

    pub fn is_empty(&self) -> bool {
        self.len == 0
    }

    pub fn write_all(&mut self, buf: &[u8]) -> io::Result<()> {
        if let Some(f) = &self.faults {
            let budget = f.write_budget.load(Ordering::SeqCst);
            if budget >= 0 {
                if (buf.len() as i64) > budget {
                    // write only the part within the budget, then fail: this is what a full disk does
                    let part = &buf[..budget as usize];
                    let _ = self.file.write_all(part);
                    self.len += part.len() as u64;
                    f.write_budget.store(0, Ordering::SeqCst);
                    f.failed_writes.fetch_add(1, Ordering::SeqCst);
                    return Err(io::Error::new(io::ErrorKind::StorageFull, "injected: no space left on device"));
                }
                f.write_budget.fetch_sub(buf.len() as i64, Ordering::SeqCst);
            }
        }
        // not write_all: after a failure we have to know how many bytes went in
        let mut done = 0;
        while done < buf.len() {
            match self.file.write(&buf[done..]) {
                Ok(0) => {
                    self.len += done as u64;
                    return Err(io::Error::new(io::ErrorKind::WriteZero, "write returned 0"));
                }
                Ok(n) => done += n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
                Err(e) => {
                    self.len += done as u64;
                    return Err(e);
                }
            }
        }
        self.len += done as u64;
        Ok(())
    }

    pub fn sync(&self) -> io::Result<()> {
        Faults::check_sync(&self.faults)?;
        self.file.sync_data()
    }

    /// Cuts the file back to `len` (drops the unfinished end after a failed write).
    pub fn truncate_to(&mut self, len: u64) -> io::Result<()> {
        self.file.set_len(len)?;
        // On Windows the file is not in append mode: after the cut the file pointer is still where it was. Move it to the new end, or a stretch of zeros would stay in between.
        #[cfg(not(unix))]
        {
            use std::io::{Seek, SeekFrom};
            self.file.seek(SeekFrom::Start(len))?;
        }
        self.len = len;
        Ok(())
    }

    pub fn try_clone_file(&self) -> io::Result<File> {
        self.file.try_clone()
    }
}

/// fsync of a directory, so that new, renamed and deleted entries reach the disk.
/// Windows has no such call (FlushFileBuffers does not take a directory handle); NTFS protects directory entries with its own journal.
pub fn sync_dir(dir: &Path) -> io::Result<()> {
    #[cfg(unix)]
    File::open(dir)?.sync_all()?;
    #[cfg(not(unix))]
    std::fs::metadata(dir)?;
    Ok(())
}

/// Creates a directory and its parents. Permissions 0700 on Unix; on Windows those of the folder above (the user's own AppData).
pub fn create_dir_all(dir: &Path) -> io::Result<()> {
    let mut b = std::fs::DirBuilder::new();
    b.recursive(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::DirBuilderExt;
        b.mode(0o700);
    }
    b.create(dir)
}

/// Opens (or creates) a small file that only its owner may read and write.
pub fn open_private(path: &Path) -> io::Result<File> {
    let mut how = OpenOptions::new();
    how.create(true).truncate(false).write(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        how.mode(0o600);
    }
    how.open(path)
}

/// Fills a buffer from a given position without moving the shared file position (several threads read one file at once).
pub fn read_exact_at(file: &File, buf: &mut [u8], offset: u64) -> io::Result<()> {
    #[cfg(unix)]
    {
        std::os::unix::fs::FileExt::read_exact_at(file, buf, offset)
    }
    #[cfg(windows)]
    {
        use std::os::windows::fs::FileExt;
        let mut done = 0;
        while done < buf.len() {
            match file.seek_read(&mut buf[done..], offset + done as u64) {
                Ok(0) => return Err(io::ErrorKind::UnexpectedEof.into()),
                Ok(n) => done += n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => {}
                Err(e) => return Err(e),
            }
        }
        Ok(())
    }
}
