use crate::binary::decode_module;
use crate::cache::{CacheStats, CheckCache};
use crate::check::check_module;
use crate::diagnostic::Diagnostic;
use crate::genes::LoadedGene;
use crate::holes::{extract_holes, HoleBrief};
use crate::ir::Module;
use crate::wire::{
    decode_wire_json, decode_wire_json_with_imports, decode_wire_json_with_imports_and_schemas,
    module_to_wire_json,
};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

pub struct CompileResult {
    pub source_name: String,
    pub module: Option<Module>,
    pub diagnostics: Vec<Diagnostic>,
    pub holes: Vec<HoleBrief>,
    pub cache_stats: CacheStats,
}

impl CompileResult {
    pub fn success(&self) -> bool {
        self.module.is_some() && self.diagnostics.is_empty()
    }

    pub fn is_partial(&self) -> bool {
        !self.holes.is_empty()
    }

    pub fn status_str(&self) -> &'static str {
        if !self.success() {
            "invalid"
        } else if self.is_partial() {
            "partial"
        } else {
            "complete"
        }
    }

    pub fn to_dict(&self, include_ir: bool) -> Value {
        let mut res = json!({
            "source": self.source_name,
            "success": self.success(),
            "status": self.status_str(),
            "diagnostics": self.diagnostics,
            "holes": self.holes,
            "cache": self.cache_stats,
        });
        if let Some(module) = &self.module {
            let obj = res.as_object_mut().expect("object");
            obj.insert("program_id".to_owned(), json!(module.program_id()));
            obj.insert("nodes".to_owned(), json!(module.nodes.len()));
            obj.insert("aliases".to_owned(), json!(module.aliases.len()));
            if include_ir {
                obj.insert("ir".to_owned(), module_to_wire_json(module));
            }
        }
        res
    }
}

pub struct Compiler {
    cache_path: Option<PathBuf>,
}

impl Compiler {
    pub fn new(cache_path: Option<PathBuf>) -> Self {
        Self { cache_path }
    }

    pub fn without_cache() -> Self {
        Self::new(None)
    }

    pub fn compile_module(&self, module: Module, source_name: &str) -> CompileResult {
        let mut cache = CheckCache::new(self.cache_path.clone());
        let mut diagnostics = check_module(&module, &mut cache);
        let holes = if diagnostics.is_empty() {
            extract_holes(&module).unwrap_or_else(|error| {
                diagnostics.push(error);
                Vec::new()
            })
        } else {
            Vec::new()
        };
        CompileResult {
            source_name: source_name.to_owned(),
            module: Some(module),
            diagnostics,
            holes,
            cache_stats: cache.stats,
        }
    }

    pub fn compile_bytes(&self, bytes: &[u8], source_name: &str) -> CompileResult {
        match decode_module(bytes) {
            Ok(module) => self.compile_module(module, source_name),
            Err(diag) => CompileResult {
                source_name: source_name.to_owned(),
                module: None,
                diagnostics: vec![diag],
                holes: Vec::new(),
                cache_stats: CacheStats::default(),
            },
        }
    }

    pub fn compile_wire(&self, json_bytes: &[u8], source_name: &str) -> CompileResult {
        match decode_wire_json(json_bytes) {
            Ok(module) => self.compile_module(module, source_name),
            Err(diagnostics) => CompileResult {
                source_name: source_name.to_owned(),
                module: None,
                diagnostics,
                holes: Vec::new(),
                cache_stats: CacheStats::default(),
            },
        }
    }

    pub fn compile_wire_with_genes(
        &self,
        json_bytes: &[u8],
        source_name: &str,
        active_genes: &[&LoadedGene],
    ) -> (CompileResult, BTreeSet<String>) {
        self.compile_wire_with_imports(json_bytes, source_name, active_genes, &BTreeMap::new())
    }

    pub fn compile_wire_with_imports(
        &self,
        json_bytes: &[u8],
        source_name: &str,
        active_genes: &[&LoadedGene],
        imported_modules: &BTreeMap<String, Module>,
    ) -> (CompileResult, BTreeSet<String>) {
        match decode_wire_json_with_imports(json_bytes, active_genes, imported_modules) {
            Ok((module, exercised)) => (self.compile_module(module, source_name), exercised),
            Err(diagnostics) => (
                CompileResult {
                    source_name: source_name.to_owned(),
                    module: None,
                    diagnostics,
                    holes: Vec::new(),
                    cache_stats: CacheStats::default(),
                },
                BTreeSet::new(),
            ),
        }
    }

    pub fn compile_wire_with_imports_and_schemas(
        &self,
        json_bytes: &[u8],
        source_name: &str,
        active_genes: &[&LoadedGene],
        imported_modules: &BTreeMap<String, Module>,
        imported_sources: &BTreeMap<String, String>,
    ) -> (CompileResult, BTreeSet<String>) {
        match decode_wire_json_with_imports_and_schemas(
            json_bytes,
            active_genes,
            imported_modules,
            imported_sources,
        ) {
            Ok((module, exercised)) => (self.compile_module(module, source_name), exercised),
            Err(diagnostics) => (
                CompileResult {
                    source_name: source_name.to_owned(),
                    module: None,
                    diagnostics,
                    holes: Vec::new(),
                    cache_stats: CacheStats::default(),
                },
                BTreeSet::new(),
            ),
        }
    }
}
