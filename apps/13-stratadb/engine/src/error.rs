//! The error type of the engine and the text of every message.

use std::fmt;

/// key -> text. `{name}` is filled in from the arguments of the error; the tests check that every key is used and exists.
pub static MESSAGES: &[(&str, &str)] = &[
    ("err.io", "I/O error ({what}): {detail}"),
    ("err.locked", "Data directory {dir} is in use by another process (for example a running server). Stop it first."),
    ("err.fatal", "The storage hit an unrecoverable error and the database is now read-only; check the disk and restart: {detail}"),
    ("err.write_stalled", "Write rejected: background flush/compaction keeps failing (the disk may be full): {detail}"),
    ("err.shutting_down", "The database is shutting down"),
    ("err.key_too_large", "Key is too long (at most {max} bytes)"),
    ("err.batch_too_large", "Write batch is too large (at most {max} bytes)"),
    ("err.seq_exhausted", "Sequence numbers are exhausted"),
    ("err.internal", "Internal error: {detail}"),
    ("err.log_broken", "Log file {file} could not be restored to a clean state after a failed write; writes are disabled"),
    ("err.wal_sync", "fsync of write-ahead log {file} failed: {detail}"),
    ("err.sst_version", "Table file {file} has unsupported format version {version}"),
    ("err.corrupt.log_header", "Corruption: log file {file} has an invalid header"),
    ("err.corrupt.log_record", "Corruption: record at offset {offset} of log file {file} failed its checksum"),
    ("err.corrupt.wal_batch", "Corruption: batch at offset {offset} of write-ahead log {file} cannot be decoded or breaks the sequence"),
    ("err.corrupt.sst_footer", "Corruption: table file {file} has an invalid footer or is truncated"),
    ("err.corrupt.sst_block", "Corruption: block at offset {offset} of table file {file} failed its checksum"),
    ("err.corrupt.sst_content", "Corruption: table file {file} is inconsistent ({detail})"),
    ("err.corrupt.size_mismatch", "Corruption: {file} should be {expected} bytes but is {actual} bytes"),
    ("err.corrupt.missing_file", "Corruption: file {file} is missing"),
    ("err.corrupt.manifest", "Corruption: manifest {file} is invalid ({detail})"),
    ("err.corrupt.current", "Corruption: the {file} file is missing or invalid (data files exist, so this cannot be opened as a new database)"),
    ("err.dest_not_empty", "Destination directory {dir} already exists and is not empty"),
    ("err.dir_not_found", "Directory {dir} does not exist"),
    ("err.not_a_database", "{dir} is not a StrataDB data directory"),
];

/// The text of a message with its arguments filled in. An unknown key comes back as it is.
fn text(key: &str, args: &[(&'static str, String)]) -> String {
    let Some((_, template)) = MESSAGES.iter().find(|(k, _)| *k == key) else { return key.to_string() };
    let mut out = String::with_capacity(template.len() + 32);
    let mut rest = *template;
    while let Some(open) = rest.find('{') {
        out.push_str(&rest[..open]);
        let after = &rest[open + 1..];
        let close = after.find('}').unwrap_or(after.len());
        match args.iter().find(|(name, _)| *name == &after[..close]) {
            Some((_, value)) => out.push_str(value),
            None => out.push_str(&rest[open..(open + close + 2).min(rest.len())]),
        }
        rest = &after[(close + 1).min(after.len())..];
    }
    out + rest
}

/// `code` is stable and meant for programs; `key` and `args` make the text for people.
#[derive(Clone, Debug)]
pub struct Error {
    pub code: &'static str,
    pub key: &'static str,
    pub args: Vec<(&'static str, String)>,
}

pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn new(code: &'static str, key: &'static str, args: Vec<(&'static str, String)>) -> Error {
        Error { code, key, args }
    }

    /// An I/O error; `what` says what was being done (usually the path of a file).
    pub fn io(what: impl fmt::Display, e: std::io::Error) -> Error {
        Error::new("io", "err.io", vec![("what", what.to_string()), ("detail", e.to_string())])
    }

    pub fn corruption(key: &'static str, args: Vec<(&'static str, String)>) -> Error {
        Error::new("corruption", key, args)
    }

    pub fn invalid(key: &'static str, args: Vec<(&'static str, String)>) -> Error {
        Error::new("invalid_argument", key, args)
    }

    pub fn is_corruption(&self) -> bool {
        self.code == "corruption"
    }
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&text(self.key, &self.args))
    }
}

impl std::error::Error for Error {}

#[cfg(test)]
mod tests {
    use super::*;

    /// Every key used in the source has a text, and every text is used.
    #[test]
    fn keys_used_in_source_exist() {
        let mut sources = String::new();
        let mut stack = vec![std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("src")];
        while let Some(dir) = stack.pop() {
            for e in std::fs::read_dir(&dir).unwrap() {
                let p = e.unwrap().path();
                if p.is_dir() {
                    stack.push(p);
                } else if p.extension().is_some_and(|x| x == "rs") {
                    let code = std::fs::read_to_string(&p).unwrap();
                    // without the table itself
                    sources.push_str(match code.find("pub static MESSAGES") {
                        Some(at) => &code[at + code[at..].find("\n];").unwrap()..],
                        None => &code,
                    });
                }
            }
        }
        let used: std::collections::HashSet<&str> =
            sources.split('"').filter(|s| s.starts_with("err.") && !s.ends_with('.') && s.chars().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '.' || c == '_')).collect();
        let known: std::collections::HashSet<&str> = MESSAGES.iter().map(|(k, _)| *k).collect();
        assert!(known.len() == MESSAGES.len() && known.len() > 20, "a key stands there twice, or the table was not read");
        assert_eq!(used, known);
    }

    #[test]
    fn placeholders_are_filled_in() {
        let e = Error::io("/x/y", std::io::Error::other("boom"));
        assert_eq!((e.code, e.to_string().as_str()), ("io", "I/O error (/x/y): boom"));
        assert_eq!(text("no.such.key", &[]), "no.such.key");
        assert_eq!(text("err.key_too_large", &[]), "Key is too long (at most {max} bytes)"); // a missing argument stays visible
        assert_eq!(text("err.key_too_large", &[("max", "9".into())]), "Key is too long (at most 9 bytes)");
    }
}
