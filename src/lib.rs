#![forbid(unsafe_code)]

pub mod agent;
pub mod benchmark;
pub mod bf2p;
pub mod binary;
pub mod bindgen;
pub mod brief;
pub mod cache;
pub mod check;
pub mod compact;
pub mod compiler;
pub mod crypto;
pub mod diagnostic;
pub mod evolve;
pub mod faults;
pub mod genes;
pub mod hash;
pub mod holes;
pub mod ir;
mod native;
mod native_text;
pub mod selfhost;
pub mod serve;
pub mod source;
pub mod verify;
pub mod vm;
pub mod wire;

pub use compiler::{CompileResult, Compiler};
