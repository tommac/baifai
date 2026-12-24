//! Content-addressed checking cache for BAIFAI 2.0 nodes.
//!
//! Because `NodeId` cryptographically commits to the node's alpha-canonical structure and all
//! callee `NodeId`s / `SccId`s, a diagnostic-free check record for `(NodeId, callee_sig_hash)`
//! is immutable and collision-safe across parallel processes.

use crate::binary::atomic_write_bytes;
use crate::ir::{effects_to_bits, Module, Node, NodeId};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};

/// Raise this whenever the checker or the prover starts refusing modules it used to accept.
const CACHE_SCHEMA: u32 = 3;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CacheEntry {
    pub deps_fingerprint: String,
    pub partial: bool,
}

#[derive(Serialize, Deserialize)]
struct CacheFile {
    schema: u32,
    entries: BTreeMap<String, CacheEntry>,
}

#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct CacheStats {
    pub hits: usize,
    pub misses: usize,
    pub invalidated: usize,
}

pub struct CheckCache {
    path: Option<PathBuf>,
    entries: BTreeMap<String, CacheEntry>,
    dirty: bool,
    pub stats: CacheStats,
}

impl CheckCache {
    pub fn new(path: Option<PathBuf>) -> Self {
        let entries = path.as_ref().and_then(|p| load(p)).unwrap_or_default();
        Self {
            path,
            entries,
            dirty: false,
            stats: CacheStats::default(),
        }
    }

    pub fn deps_fingerprint(node: &Node, module: &Module) -> Option<String> {
        let mut hasher = Sha256::new();
        hasher.update(b"BAIFAI2:CACHE_DEPS\0");
        for dep_id in node.dependencies() {
            let dep = module.nodes.get(&dep_id)?;
            hasher.update(dep_id.0);
            hasher.update([match dep.kind {
                crate::ir::NodeKind::Fn => 0,
                crate::ir::NodeKind::Test => 1,
            }]);
            hasher.update((dep.params.len() as u32).to_le_bytes());
            for p in &dep.params {
                hasher.update(p.to_string().as_bytes());
                hasher.update([0]);
            }
            hasher.update(dep.return_type.to_string().as_bytes());
            hasher.update([0, effects_to_bits(&dep.effects)]);
        }
        let digest: [u8; 32] = hasher.finalize().into();
        Some(NodeId(digest).to_hex())
    }

    pub fn is_cached_valid(&mut self, node: &Node, module: &Module) -> bool {
        if self.path.is_none() {
            self.stats.misses += 1;
            return false;
        }
        let Some(fp) = Self::deps_fingerprint(node, module) else {
            self.stats.misses += 1;
            return false;
        };
        let key = node.id.to_hex();
        if let Some(entry) = self.entries.get(&key) {
            if entry.deps_fingerprint == fp {
                self.stats.hits += 1;
                return true;
            }
            self.stats.invalidated += 1;
        }
        self.stats.misses += 1;
        false
    }

    pub fn record_valid(&mut self, node: &Node, module: &Module) {
        if self.path.is_none() {
            return;
        }
        let Some(fp) = Self::deps_fingerprint(node, module) else {
            return;
        };
        self.entries.insert(
            node.id.to_hex(),
            CacheEntry {
                deps_fingerprint: fp,
                partial: node.has_holes(),
            },
        );
        self.dirty = true;
    }

    pub fn save(&self) {
        if !self.dirty {
            return;
        }
        let Some(path) = &self.path else {
            return;
        };
        let file = CacheFile {
            schema: CACHE_SCHEMA,
            entries: self.entries.clone(),
        };
        if let Ok(mut bytes) = serde_json::to_vec_pretty(&file) {
            bytes.push(b'\n');
            let _ = atomic_write_bytes(path, &bytes);
        }
    }
}

fn load(path: &Path) -> Option<BTreeMap<String, CacheEntry>> {
    let raw = fs::read(path).ok()?;
    let parsed: CacheFile = serde_json::from_slice(&raw).ok()?;
    (parsed.schema == CACHE_SCHEMA).then_some(parsed.entries)
}
