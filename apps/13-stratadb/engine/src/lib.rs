//! StrataDB: a persistent key-value store built on an LSM tree. Only the Rust standard library is used.
//!
//! It comes from the author's own repository github.com/yirenqiao/1219 (05-database-stratadb). The Redis-compatible server,
//! the admin page and the command line were left out; Windows support, vector search (`vector`) and a C interface for Python (`ffi`) were added.
#![deny(unsafe_code)]

pub mod engine;
pub mod error;
pub mod ffi;
pub mod util;
pub mod vector;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
