//! Editable SSA source. Intern repeated types and prefer symbolic calls so editing a
//! declaration does not require regenerating the hashes in all of its callers.
use crate::binary::MAX_MODULE_BYTES;
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, Node, NodeId, Type};
use crate::wire::node_to_json;
use serde_json::{json, Map, Value};
use std::collections::BTreeMap;

// Visit only type positions. An integer anywhere else (including an instruction's
// destination, immediate, tag or hole ID) must never turn into a type.
fn visit_types(
    decl: &mut Value,
    mut visit: impl FnMut(&mut Value) -> Result<(), Diagnostic>,
) -> Result<(), Diagnostic> {
    for ty in decl
        .get_mut("in")
        .and_then(Value::as_array_mut)
        .into_iter()
        .flatten()
    {
        visit(ty)?;
    }
    if let Some(ty) = decl.get_mut("out") {
        visit(ty)?;
    }
    for key in ["dec", "pre", "post", "body"] {
        let Some(blocks) = decl
            .get_mut(key)
            .and_then(|v| v.get_mut("b"))
            .and_then(Value::as_array_mut)
        else {
            continue;
        };
        for block in blocks {
            for ty in block
                .get_mut("p")
                .and_then(Value::as_array_mut)
                .into_iter()
                .flatten()
            {
                visit(ty)?;
            }
            for inst in block
                .get_mut("i")
                .and_then(Value::as_array_mut)
                .into_iter()
                .flatten()
            {
                let positions: &[usize] = match inst.get(1).and_then(Value::as_str) {
                    Some("inj" | "hole") => &[3],
                    Some("map_new") => &[2, 3],
                    Some("list_new" | "list_of") => &[2],
                    _ => &[],
                };
                for &pos in positions {
                    if let Some(ty) = inst.get_mut(pos) {
                        visit(ty)?;
                    }
                }
            }
        }
    }
    Ok(())
}

/// Expand one level only. Pool entries are ordinary closed types, so neither
/// cycles nor recursively growing definitions can enter through the pool.
pub fn expand_type_pool(root: &mut Value) -> Result<(), Diagnostic> {
    let Some(pool) = root.as_object_mut().and_then(|m| m.remove("type_pool")) else {
        return Ok(());
    };
    let pool = pool
        .as_array()
        .ok_or_else(|| Diagnostic::error("E_WIRE", "type_pool must be an array"))?;
    let mut sizes = Vec::new();
    for (i, ty) in pool.iter().enumerate() {
        Type::from_json(ty)
            .map_err(|e| Diagnostic::error("E_WIRE", format!("type_pool[{i}]: {e}")))?;
        sizes.push(serde_json::to_vec(ty).expect("type").len());
    }
    let mut budget = MAX_MODULE_BYTES;
    for decl in root
        .get_mut("declarations")
        .and_then(Value::as_array_mut)
        .into_iter()
        .flatten()
    {
        visit_types(decl, |ty| expand_type(ty, pool, &sizes, &mut budget))?;
    }
    Ok(())
}

fn expand_type(
    ty: &mut Value,
    pool: &[Value],
    sizes: &[usize],
    budget: &mut usize,
) -> Result<(), Diagnostic> {
    if ty.is_number() {
        let slot = ty
            .as_u64()
            .and_then(|n| usize::try_from(n).ok())
            .filter(|&n| n < pool.len())
            .ok_or_else(|| Diagnostic::error("E_WIRE", format!("unknown type_pool index {ty}")))?;
        *budget = budget.checked_sub(sizes[slot]).ok_or_else(|| {
            Diagnostic::error(
                "E_MODULE_SIZE",
                "expanded type references exceed module budget",
            )
        })?;
        *ty = pool[slot].clone();
    } else if let Some(obj) = ty.as_object_mut() {
        for (key, child) in obj {
            if key == "list" {
                expand_type(child, pool, sizes, budget)?;
            } else if let Some(items) = child.as_array_mut() {
                for item in items {
                    expand_type(item, pool, sizes, budget)?;
                }
            }
        }
    }
    Ok(())
}

/// A symbolic declaration is stable across ordinary edits to its named callees.
pub(crate) fn symbolic_declaration(module: &Module, node: &Node) -> Value {
    let mut d = node_to_json(node, module);
    let obj = d.as_object_mut().expect("node");
    obj.remove("node_id");
    obj.remove("cert");
    for key in ["body", "dec", "pre", "post"] {
        let Some(blocks) = obj.get_mut(key).and_then(|r| r["b"].as_array_mut()) else {
            continue;
        };
        for block in blocks {
            for inst in block["i"].as_array_mut().expect("insts") {
                if inst[1] == "call" {
                    // Own recursion already uses call_self. Here @self is an
                    // SCC peer whose literal name happens to be reserved.
                    if inst[2] == "@self" {
                        inst[2] = json!("self");
                        continue;
                    }
                    if let Some(target) = inst[2]
                        .as_str()
                        .and_then(|s| s.strip_prefix('#'))
                        .and_then(|s| NodeId::from_hex(s).ok())
                        .and_then(|id| module.primary_alias(&id))
                        .filter(|s| !s.is_empty() && *s != "self")
                    {
                        inst[2] = json!(format!("@{target}"));
                    }
                }
            }
        }
    }
    d
}

/// SCCs with identical local structure can use lexical bind order as the
/// final tie breaker. Extra aliases must not silently exchange member IDs.
pub fn module_to_source(module: &Module) -> Result<Value, Vec<Diagnostic>> {
    let mut bindings = Module::new(module.name.clone());
    for node in module.nodes.values() {
        let mut previous = None;
        let members = if node.scc_members.is_empty() {
            std::slice::from_ref(&node.id)
        } else if node.scc_members.first() == Some(&node.id) {
            &node.scc_members
        } else {
            continue;
        };
        for id in members {
            let names = || {
                module
                    .aliases
                    .iter()
                    .filter_map(|(name, target)| (target == id).then_some(name.as_str()))
            };
            let selected = names()
                .find(|&name| {
                    !name.is_empty() && name != "self" && previous.is_none_or(|p| name > p)
                })
                .or_else(|| names().find(|&name| !name.is_empty() && name != "self"))
                .or_else(|| names().next());
            if let Some(name) = selected {
                bindings.aliases.insert(name.to_owned(), *id);
                previous = Some(name);
            }
        }
    }
    let source = emit_source(module, &bindings);
    let decoded = crate::wire::decode_wire_value(&source)?;
    if decoded.program_id() != module.program_id() {
        return Err(vec![Diagnostic::error(
            "E_SOURCE_IDENTITY",
            "cannot recover source bindings with the original program identity",
        )]);
    }
    Ok(source)
}

/// Intern repeated compound types in first-use order. Proof metadata is
/// deliberately excluded so editing cannot carry old evidence forward.
fn emit_source(module: &Module, bindings: &Module) -> Value {
    let mut aliases = Map::new();
    let mut decls = Vec::new();
    for node in module.nodes.values() {
        decls.push(symbolic_declaration(bindings, node));
    }
    for (name, id) in &module.aliases {
        if let Some(primary) = bindings.primary_alias(id).filter(|&p| p != name) {
            let target = match primary {
                "" | "self" => format!("#{id}"),
                _ => format!("@{primary}"),
            };
            aliases.insert(name.clone(), json!(target));
        }
    }
    decls.sort_by(|a, b| a["bind"].as_str().cmp(&b["bind"].as_str()));
    let mut counts = BTreeMap::new();
    for d in &mut decls {
        visit_types(d, |ty| {
            if ty.is_object() {
                *counts.entry(ty.to_string()).or_insert(0usize) += 1;
            }
            Ok(())
        })
        .expect("count types");
    }
    let mut slots = BTreeMap::new();
    let mut pool = Vec::new();
    for d in &mut decls {
        visit_types(d, |ty| {
            if ty.is_object() && counts[&ty.to_string()] > 1 {
                let index = slots.entry(ty.to_string()).or_insert_with(|| {
                    pool.push(ty.take());
                    pool.len() - 1
                });
                *ty = json!(*index);
            }
            Ok(())
        })
        .expect("intern types");
    }
    let mut result = json!({"ir_version": crate::binary::IR_VERSION, "name": module.name, "declarations": decls});
    if !aliases.is_empty() {
        result["aliases"] = Value::Object(aliases);
    }
    if !pool.is_empty() {
        result["type_pool"] = Value::Array(pool);
    }
    result
}
