//! Optional native-v1 profile. Import stubs are guest-compiled typed holes.
//! Link by the complete canonical stub identity, never by name or hole number
//! alone. Ordinary v2 execution and the proof gate cannot resolve the imports.
use crate::binary64;

use crate::diagnostic::Diagnostic;
use crate::ir::{Module, NodeKind, Type};
use crate::selfhost::{self_build, Build};
use crate::vm::{RuntimeValue, Vm, VmConfig};
use crate::wire::decode_wire_value;
use crate::Compiler;
use serde_json::{json, Value};
use std::collections::BTreeSet;

const PREFIX: &str = "native.v1.";
const ADD: u32 = 0x4201;
const SUB: u32 = 0x4202;
const MUL: u32 = 0x4203;
const DIV: u32 = 0x4204;
const WIDE: u32 = 0x4205;
pub(crate) const WRITE: u32 = 0x4206;
const IMPORTS: &[(u32, &str)] = &[
    (ADD, "f64_add"),
    (SUB, "f64_sub"),
    (MUL, "f64_mul"),
    (DIV, "f64_div"),
    (WIDE, "mul_shr_i128"),
    (WRITE, "io.write_bytes"),
];

fn declarations() -> Vec<Value> {
    IMPORTS
        .iter()
        .map(|&(code, name)| {
            let (params, result, effects) = match code {
                WIDE => (vec!["i64"; 3], "i64", vec![]),
                WRITE => (vec!["bytes"], "unit", vec!["io.out"]),
                _ => (vec!["i64"; 2], "i64", vec![]),
            };
            json!({
                "bind": format!("{PREFIX}{name}"),"k":"fn","in":params,"out":result,"eff":effects,
                "body":{"b":[{"p":[],"i":[[0,"hole",code,result]],"t":["ret","%0"]}]}
            })
        })
        .collect()
}

fn invalid(reason: impl Into<String>) -> Vec<Diagnostic> {
    vec![Diagnostic::error("E_NATIVE_ABI", reason)]
}

// Only accept complete sets of canonical imported nodes. Check after both
// assembly and file loading, before executing any user code.
fn validate(module: &Module) -> Result<(), Vec<Diagnostic>> {
    let expected = decode_wire_value(&json!({
        "ir_version":2,"name":"imports","declarations":declarations()
    }))?;
    for (alias, id) in &expected.aliases {
        if module.aliases.get(alias) != Some(id) || module.nodes.get(id) != expected.nodes.get(id) {
            return Err(invalid(format!(
                "missing or invalid native-v1 import {alias}"
            )));
        }
    }
    if module
        .nodes
        .values()
        .any(|n| n.has_holes() && !expected.nodes.contains_key(&n.id))
    {
        return Err(invalid(
            "unresolved hole outside the native-v1 import table",
        ));
    }
    Ok(())
}

/// Lower native instructions to checked calls. Every byte of the resulting
/// binary comes from the guest. The host comparison is mandatory.
pub fn build(guest: &[u8], source: &[u8], max_steps: usize) -> Result<Build, Vec<Diagnostic>> {
    let mut wire: Value = serde_json::from_slice(source).map_err(|e| invalid(e.to_string()))?;
    if wire["ir_version"] != 2 || wire["profile"] != "native-v1" {
        return Err(invalid("expected IR version 2 and profile native-v1"));
    }
    wire.as_object_mut().unwrap().remove("profile");
    let decls = wire["declarations"]
        .as_array_mut()
        .ok_or_else(|| invalid("expected declarations array"))?;
    let mut used = BTreeSet::new();
    for decl in decls.iter_mut() {
        if decl["bind"].as_str().is_some_and(|s| s.starts_with(PREFIX)) {
            return Err(invalid("native.v1.* is reserved for the ABI"));
        }
        // Contracts remain ordinary v2 regions. Runtime dispatch is available
        // only inside imported function bodies with validated signatures.
        if let Some(blocks) = decl
            .get_mut("body")
            .and_then(|v| v.get_mut("b"))
            .and_then(Value::as_array_mut)
        {
            for block in blocks {
                for inst in block
                    .get_mut("i")
                    .and_then(Value::as_array_mut)
                    .into_iter()
                    .flatten()
                {
                    let Some((_, name)) =
                        IMPORTS.iter().find(|(_, op)| inst[1].as_str() == Some(op))
                    else {
                        continue;
                    };
                    let parts = inst.as_array_mut().unwrap();
                    used.insert(*name);
                    parts[1] = json!("call");
                    parts.insert(2, json!(format!("@{PREFIX}{name}")));
                }
            }
        }
    }
    decls.extend(declarations());
    let input = serde_json::to_vec(&wire).map_err(|e| invalid(e.to_string()))?;
    let mut built = self_build(guest, &input, max_steps, true, true)?;
    validate(&crate::binary::decode_module(&built.bytes).map_err(|e| vec![e])?)?;
    built.report["native_instructions"] = json!(used);
    built.report["profile"] = json!("native-v1");
    Ok(built)
}

pub(crate) fn numeric(code: u32, args: &[RuntimeValue]) -> Result<RuntimeValue, Diagnostic> {
    use RuntimeValue::I64;
    let malformed = || Diagnostic::error("E_NATIVE_ABI", "invalid native arguments");
    let result = match (code, args) {
        (WIDE, [I64(x), I64(y), I64(k)]) => {
            if !(0..=127).contains(k) {
                return Err(Diagnostic::error(
                    "E_SHIFT",
                    "mul_shr_i128 requires shift in 0..=127",
                ));
            }
            let scaled = (*x as i128 * *y as i128) >> *k;
            scaled.clamp(i64::MIN as i128, i64::MAX as i128) as i64
        }
        (op, [I64(x), I64(y)]) => {
            let f = match op {
                ADD => binary64::add,
                SUB => binary64::sub,
                MUL => binary64::mul,
                DIV => binary64::div,
                _ => return Err(malformed()),
            };
            f(*x as u64, *y as u64) as i64
        }
        _ => return Err(malformed()),
    };
    Ok(I64(result))
}

pub struct Execution {
    pub output: Vec<u8>,
    pub report: Value,
}

pub fn run(bytes: &[u8], entry: &str, mut cfg: VmConfig) -> Result<Execution, Vec<Diagnostic>> {
    let checked = Compiler::without_cache().compile_bytes(bytes, "native-v1");
    if !checked.success() {
        return Err(checked.diagnostics);
    }
    let module = checked.module.unwrap();
    validate(&module)?;
    let main = module
        .resolve_node(entry)
        .ok_or_else(|| invalid("missing native entrypoint"))?;
    if main.kind != NodeKind::Fn
        || !main.params.is_empty()
        || !matches!(main.return_type, Type::Unit | Type::I64)
    {
        return Err(invalid(
            "native entry must be fn () -> unit or fn () -> i64",
        ));
    }
    cfg.trust_verified_contracts = false;
    let mut vm = Vm::new(&module, cfg, None);
    vm.enable_native();
    let result = vm.eval_function(main, vec![]).map_err(|e| vec![e])?;
    let output = vm.take_native_output();
    let report = json!({
        "success":true,"profile":"native-v1","program_id":module.program_id(),
        "result":result.to_json(),"output_bytes":output.len(),
        "steps":vm.steps(),"contract_steps":vm.contract_steps()
    });
    Ok(Execution { output, report })
}

#[cfg(test)]
mod tests {
    use super::*;
    use RuntimeValue::I64;

    #[test]
    fn signed_wide_multiply_shifts_before_saturation() {
        let wide = |x, y, k| numeric(WIDE, &[I64(x), I64(y), I64(k)]);
        assert_eq!(wide(i64::MAX, i64::MAX, 63).unwrap(), I64(i64::MAX - 1));
        assert_eq!(wide(i64::MIN, i64::MIN, 0).unwrap(), I64(i64::MAX));
        assert_eq!(wide(i64::MIN, i64::MAX, 1).unwrap(), I64(i64::MIN));
        assert_eq!(wide(-3, 1, 1).unwrap(), I64(-2));
        assert_eq!(wide(-1, 1, 127).unwrap(), I64(-1));
        for k in [-1, 128, i64::MAX] {
            assert_eq!(wide(1, 1, k).unwrap_err().code, "E_SHIFT");
        }
        assert_eq!(
            numeric(ADD, &[RuntimeValue::Unit, I64(0)])
                .unwrap_err()
                .code,
            "E_NATIVE_ABI"
        );
    }
}
