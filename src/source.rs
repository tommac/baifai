//! Editable SSA source. Intern repeated types and prefer symbolic calls so editing a
//! declaration does not require regenerating the hashes in all of its callers.
use crate::binary::MAX_MODULE_BYTES;
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, Node, NodeId, Type, TypeBudget, MAX_TYPE_PARTS};
use crate::wire::{node_to_json_with, TypeWriter};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, BTreeSet};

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

/// The types a JSON module can name: by a number in its `type_pool`, by `&name` in its `types`.
/// Every use copies the type, so it is charged first.
#[derive(Default)]
pub struct TypePool {
    numbered: Vec<(Type, usize)>,
    named: BTreeMap<String, (Type, usize)>,
    pub(crate) budget: TypeBudget,
}

impl TypePool {
    /// Adds the closed types of `type_pool`. Named types can't use them, so they come first.
    pub(crate) fn number(&mut self, root: &Value) -> Result<(), Diagnostic> {
        if let Some(entries) = root.get("type_pool") {
            let entries = entries
                .as_array()
                .ok_or_else(|| Diagnostic::error("E_WIRE", "type_pool must be an array"))?;
            for (i, entry) in entries.iter().enumerate() {
                let ty = Type::from_json(entry)
                    .map_err(|e| Diagnostic::error("E_WIRE", format!("type_pool[{i}]: {e}")))?;
                let parts = ty.parts();
                self.numbered.push((ty, parts));
            }
        }
        Ok(())
    }

    /// Adds types that can use each other's names.
    pub(crate) fn name(&mut self, raw: &Map<String, Value>) -> Result<(), Diagnostic> {
        let error = |message| Err(Diagnostic::error("E_WIRE", message));
        let mut open = BTreeSet::new();
        let mut stack: Vec<&str> = raw.keys().rev().map(String::as_str).collect();
        while let Some(&name) = stack.last() {
            let Some(value) = raw.get(name) else {
                return error(format!("unknown wire type alias '&{name}'"));
            };
            if self.named.contains_key(name) {
                stack.pop();
            } else if open.insert(name) {
                // The names it uses come first. One that is still open leads back to itself.
                let mut used = Vec::new();
                names_in(value, &mut used);
                let unfinished = |n: &&&str| open.contains(**n) && !self.named.contains_key(**n);
                if let Some(back) = used.iter().find(unfinished) {
                    return error(format!("cyclic wire type alias '&{back}'"));
                }
                stack.extend(used);
            } else {
                stack.pop();
                let ty = self.read(value);
                self.budget.check()?;
                match ty {
                    Ok(ty) => {
                        let parts = ty.parts();
                        self.named.insert(name.to_owned(), (ty, parts));
                    }
                    Err(e) => return error(format!("invalid wire type alias '{name}': {e}")),
                }
            }
        }
        Ok(())
    }

    pub fn read(&self, value: &Value) -> Result<Type, String> {
        let mut parts = 0;
        Type::from_json_with(value, &mut |value| {
            let known = match value {
                Value::Number(n) if !self.numbered.is_empty() => {
                    let index = n.as_u64().and_then(|n| usize::try_from(n).ok());
                    let entry = index.and_then(|i| self.numbered.get(i));
                    Some(entry.ok_or_else(|| format!("unknown type_pool index {n}"))?)
                }
                Value::String(s) => s.strip_prefix('&').and_then(|name| self.named.get(name)),
                _ => None,
            };
            let more = known.map_or(1, |(_, parts)| *parts);
            parts += more;
            // A type that got too large is charged as a whole, which fails.
            let charge = if parts > MAX_TYPE_PARTS { parts } else { more };
            self.budget.charge(charge).map_err(|e| e.message.clone())?;
            Ok(known.map(|(ty, _)| ty.clone()))
        })
    }
}

fn names_in<'v>(value: &'v Value, out: &mut Vec<&'v str>) {
    match value {
        Value::String(s) => out.extend(s.strip_prefix('&')),
        Value::Array(items) => items.iter().for_each(|item| names_in(item, out)),
        Value::Object(map) => map.values().for_each(|item| names_in(item, out)),
        _ => {}
    }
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
    symbolic_declaration_with(module, node, &mut Type::to_json)
}

fn symbolic_declaration_with(module: &Module, node: &Node, types: TypeWriter) -> Value {
    let mut d = node_to_json_with(node, module, types);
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
    let decoded = crate::wire::decode_emitted_value(&source)?;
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
    for (name, id) in &module.aliases {
        if let Some(primary) = bindings.primary_alias(id).filter(|&p| p != name) {
            let target = match primary {
                "" | "self" => format!("#{id}"),
                _ => format!("@{primary}"),
            };
            aliases.insert(name.clone(), json!(target));
        }
    }
    let mut nodes: Vec<&Node> = module.nodes.values().collect();
    nodes.sort_by_key(|node| bindings.primary_alias(&node.id));
    // How often each compound type is used, and its place in the pool.
    let mut uses: BTreeMap<&Type, (usize, Option<usize>)> = BTreeMap::new();
    for ty in nodes.iter().flat_map(|node| node.types()) {
        if ty.parts() > 1 {
            uses.entry(ty).or_default().0 += 1;
        }
    }
    let mut pool = Vec::new();
    let mut decls = Vec::with_capacity(nodes.len());
    for node in nodes {
        decls.push(symbolic_declaration_with(
            bindings,
            node,
            &mut |ty| match uses.get_mut(ty) {
                Some((2.., slot)) => json!(*slot.get_or_insert_with(|| {
                    pool.push(ty.to_json());
                    pool.len() - 1
                })),
                _ => ty.to_json(),
            },
        ));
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
