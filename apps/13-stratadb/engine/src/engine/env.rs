//! 文件写入的薄封装：统一的权限、目录 fsync，以及测试用的故障注入。

use std::fs::{File, OpenOptions};
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU64, Ordering};
use std::sync::Arc;

/// 故障注入：模拟磁盘写满与 fsync 失败。生产配置里不启用。
#[derive(Debug)]
pub struct Faults {
    /// 还允许写入的字节数；负数表示不限制。耗尽后写入只完成一部分并返回错误（模拟写了一半）。
    pub write_budget: AtomicI64,
    /// 为 true 时 fsync 失败。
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
    /// 新建文件（已存在则失败），权限 0600，追加写。
    pub fn create(path: &Path, faults: Option<Arc<Faults>>) -> io::Result<WFile> {
        let mut how = OpenOptions::new();
        how.create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            how.append(true).mode(0o600);
        }
        // Windows：以追加方式打开的句柄没有 FILE_WRITE_DATA 权限，set_len 会失败，所以用普通写入，由文件指针保证追加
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
                    // 只写入预算内的部分，然后报错：模拟磁盘写满时的不完整写入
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
        // 不能用 write_all：出错时要知道已经写进去多少字节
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

    /// 把文件截回到 `len`（写入失败后丢弃不完整的尾部）。
    pub fn truncate_to(&mut self, len: u64) -> io::Result<()> {
        self.file.set_len(len)?;
        // Windows 上不是追加模式：截短之后文件指针还在原处，要移回新的末尾，否则中间会留下一段 0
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

/// fsync 目录，让新建 / 改名 / 删除的目录项落盘。
/// Windows 没有对应的操作（目录句柄不能 FlushFileBuffers）；NTFS 用自己的日志保护目录项。
pub fn sync_dir(dir: &Path) -> io::Result<()> {
    #[cfg(unix)]
    File::open(dir)?.sync_all()?;
    #[cfg(not(unix))]
    std::fs::metadata(dir)?;
    Ok(())
}

/// 创建目录（含父目录）。Unix 上权限为 0700；Windows 上沿用上级文件夹（用户自己的 AppData）的权限。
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

/// 打开（必要时创建）一个只有本人能读写的小文件。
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

/// 从指定位置读满缓冲区，不移动共享的读取位置（多个线程同时读一个文件）。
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
