//! Host adapter for the guest compact parser. No host tokenization or
//! lowering of input unless the caller explicitly requests a cross-check.
use crate::binary::{decode_module, encode_module};
use crate::compact::decode_compact_wire;
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, NodeKind, Type};
use crate::selfhost::{self_build, Build};
use crate::vm::{RuntimeValue as V, Vm, VmConfig};

pub const SOURCE_LIMIT: u64 = 8192;
const STEPS: usize = 50_000_000;
type Checked<T> = Result<T, Vec<Diagnostic>>;

fn reject(msg: impl Into<String>) -> Vec<Diagnostic> {
    vec![Diagnostic::error("E_GUEST_COMPACT", msg)]
}

pub struct Frontend<'a> {
    compiler: &'a [u8],
    pub parser: Module,
    pub parser_build_steps: u64,
}

impl<'a> Frontend<'a> {
    pub fn load(compiler: &'a [u8], cross_check: bool) -> Checked<Self> {
        let source = include_bytes!("../compiler/compact.bf2.json");
        let built = self_build(compiler, source, STEPS, false, cross_check)?;
        let parser = decode_module(&built.bytes).map_err(|d| vec![d])?;
        let entry = parser
            .resolve_node("compact.lower")
            .ok_or_else(|| reject("missing compact.lower"))?;
        if parser.nodes.values().any(|n| !n.effects.is_empty())
            || entry.kind != NodeKind::Fn
            || entry.params != [Type::Str]
            || entry.return_type != Type::Sum(vec![Type::Str, Type::Str])
        {
            return Err(reject("invalid compact.lower ABI"));
        }
        Ok(Self {
            compiler,
            parser,
            parser_build_steps: built.compile_steps,
        })
    }

    pub fn lower(&self, source: &str) -> Checked<(String, usize)> {
        if source.len() as u64 > SOURCE_LIMIT {
            return Err(reject("guest compact source exceeds 8192 bytes"));
        }
        let mut vm = Vm::new(
            &self.parser,
            VmConfig {
                max_steps: STEPS,
                max_heap_bytes: Some(512 * 1024 * 1024),
                max_output_bytes: Some(0),
                ..VmConfig::pure_default()
            },
            None,
        );
        let entry = self
            .parser
            .resolve_node("compact.lower")
            .expect("checked parser");
        let value = vm
            .eval_function(entry, vec![V::str(source.to_owned())])
            .map_err(|e| vec![e])?;
        if let V::Sum { tag, payload, .. } = value {
            if let V::Str(s) = payload.as_ref() {
                match tag {
                    1 => return Ok((s.to_string(), vm.steps())),
                    0 => return Err(reject(s.to_string())),
                    _ => {}
                }
            }
        }
        Err(reject("malformed result from compact.lower"))
    }

    pub fn build(&self, source: &str, cross_check: bool) -> Checked<Build> {
        let (wire, steps) = self.lower(source)?;
        if !crate::wire::is_json_wire_input(wire.as_bytes()) {
            return Err(reject("compact.lower did not return core wire"));
        }
        let mut built = self_build(self.compiler, wire.as_bytes(), STEPS, false, cross_check)?;
        if cross_check {
            let reference = decode_compact_wire(source.as_bytes())?;
            if encode_module(&reference).map_err(|e| vec![e])? != built.bytes {
                return Err(reject("guest and host compact builds differ"));
            }
        }
        built.compile_steps += self.parser_build_steps + steps as u64;
        built.report["total_guest_steps"] = built.compile_steps.into();
        built.report["frontend_build_steps"] = self.parser_build_steps.into();
        built.report["frontend_steps"] = steps.into();
        built.report["frontend_id"] = self.parser.program_id().into();
        Ok(built)
    }
}
