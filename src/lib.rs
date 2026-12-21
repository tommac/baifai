#![forbid(unsafe_code)]

pub mod agent;
pub mod benchmark;
pub mod binary;
mod binary64;
pub mod cache;
pub mod check;
pub mod compact;
pub mod compiler;
pub mod crypto;
pub mod diagnostic;
pub mod evolve;
pub mod failures;
pub mod genes;
pub mod guest_compact;
pub mod hash;
pub mod holes;
pub mod ir;
pub mod native;
mod safe_cfg;
pub mod selfhost;
pub mod serve;
pub mod source;
pub mod verify;
pub mod vm;
pub mod wire;

pub use compiler::{CompileResult, Compiler};
