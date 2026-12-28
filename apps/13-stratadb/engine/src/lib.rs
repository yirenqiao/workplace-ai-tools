//! StrataDB：基于 LSM 树的持久化键值存储引擎。只使用 Rust 标准库。
//!
//! 来自作者自己的仓库 github.com/yirenqiao/1219（05-database-stratadb）。这里去掉了 Redis 协议服务端、
//! 管理网页和命令行，加上了 Windows 支持、向量检索（`vector`）和给 Python 用的 C 接口（`ffi`）。
#![deny(unsafe_code)]

pub mod engine;
pub mod ffi;
pub mod i18n;
pub mod util;
pub mod vector;

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
