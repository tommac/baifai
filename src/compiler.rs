use crate::binary::decode_module;
use crate::check::check_module;
use crate::diagnostic::Diagnostic;
use crate::genes::LoadedGene;
use crate::holes::{extract_holes, HoleBrief};
use crate::ir::{GuardedFn, Module};
use crate::wire::{
    decode_wire_json, decode_wire_json_with_imports, decode_wire_json_with_imports_and_schemas,
    module_to_wire_json,
};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};

pub struct CompileResult {
    pub source_name: String,
    pub module: Option<Module>,
    pub diagnostics: Vec<Diagnostic>,
    pub holes: Vec<HoleBrief>,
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

    /// The end of a reply in words: the parameters that nothing reads, the generic functions that
    /// nothing calls, the functions that stand for an imported one, and the tests that the strict
    /// gate could not run.
    pub fn unread_note(&self) -> String {
        let mut note = String::new();
        if let Some(module) = &self.module {
            let mut reply = json!({});
            name_unread(&mut reply, module);
            note = unread_note(&[reply]);
            if !module.not_run.is_empty() {
                let names = module.not_run.join(", ");
                note.push_str(&format!("; not run without a permission: {names}"));
            }
            if !module.guarded.is_empty() {
                let name = |g: &GuardedFn| match &g.alias {
                    Some(alias) => format!("{alias} ({})", g.effect),
                    None => format!("#{} ({})", &g.node_id[..12], g.effect),
                };
                let names: Vec<String> = module.guarded.iter().map(name).collect();
                note.push_str(&format!("; with permission: {}", names.join(", ")));
            }
        }
        note
    }

    pub fn to_dict(&self, include_ir: bool) -> Value {
        let mut res = json!({
            "source": self.source_name,
            "success": self.success(),
            "status": self.status_str(),
            "diagnostics": self.diagnostics,
            "holes": self.holes,
        });
        if let Some(module) = &self.module {
            let obj = res.as_object_mut().expect("object");
            obj.insert("program_id".to_owned(), json!(module.program_id()));
            obj.insert("nodes".to_owned(), json!(module.nodes.len()));
            obj.insert("aliases".to_owned(), json!(module.aliases.len()));
            if self.success() {
                if !module.not_run.is_empty() {
                    obj.insert("not_run".to_owned(), json!(module.not_run));
                }
                if !module.guarded.is_empty() {
                    obj.insert("guarded".to_owned(), json!(module.guarded));
                }
            }
            if include_ir {
                obj.insert("ir".to_owned(), module_to_wire_json(module));
            }
            if self.success() {
                name_unread(&mut res, module);
            }
        }
        res
    }
}

/// Names in a reply the parameters that nothing reads, the generic functions that nothing calls and
/// the functions that stand for an imported one.
pub fn name_unread(reply: &mut Value, module: &Module) {
    let unread = module.unread_params();
    if !unread.is_empty() {
        reply["unread"] = json!(unread);
    }
    if !module.uncalled.is_empty() {
        reply["uncalled"] = json!(module.uncalled);
    }
    if !module.replaced.is_empty() {
        reply["replaced"] = json!(module.replaced);
    }
}

/// The end of a reply in words that says the same as `replies`, one for each module.
pub fn unread_note(replies: &[Value]) -> String {
    let mut note = String::new();
    let fields = [
        ("unread", "never read"),
        ("uncalled", "never called, so not checked"),
        ("replaced", "own function instead of the imported one"),
    ];
    for (field, words) in fields {
        let lists = replies.iter().filter_map(|reply| reply[field].as_array());
        let mut names: Vec<&str> = Vec::new();
        for name in lists.flatten().filter_map(Value::as_str) {
            if !names.contains(&name) {
                names.push(name);
            }
        }
        if !names.is_empty() {
            note.push_str(&format!("; {words}: {}", names.join(", ")));
        }
    }
    note
}

pub struct Compiler(());

impl Compiler {
    /// Nothing is kept from one run to the next, so what this one says rests on its own checks.
    pub fn without_cache() -> Self {
        Self(())
    }

    pub fn compile_module(&self, module: Module, source_name: &str) -> CompileResult {
        let mut diagnostics = check_module(&module);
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
        imported_sources: &BTreeMap<String, crate::bf2p::Beside>,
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
                },
                BTreeSet::new(),
            ),
        }
    }
}
