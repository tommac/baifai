#![forbid(unsafe_code)]

pub mod agent;
pub mod binary;
pub mod cache;
pub mod check;
pub mod compact;
pub mod compiler;
pub mod crypto;
pub mod diagnostic;
pub mod evolve;
pub mod genes;
pub mod hash;
pub mod holes;
pub mod ir;
pub mod serve;
pub mod verify;
pub mod vm;
pub mod wire;

pub use compiler::{CompileResult, Compiler};
