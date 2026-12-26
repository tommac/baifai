//! Commuting Swarm Patch Transactions, Content-Addressed Graph Queries, Reverse-Impact
//! Test Selection, and Machine Discovery Manifest for BAIFAI 2.0.

use crate::binary::{FORMAT_VERSION, IR_VERSION, MAX_MODULE_BYTES};
use crate::diagnostic::{Coord, Diagnostic};
use crate::holes::extract_holes;
use crate::ir::{CallTarget, Effect, InstOp, Module, Node, NodeId, NodeKind, Terminator};
use crate::source::TypePool;
use crate::wire::{
    discard, idle_measures, idle_parts, integrate_raw_nodes, name_fault, node_to_json,
    parse_operand, parse_raw_block, parse_raw_inst, parse_raw_node, unread_truths, RawBlock,
    RawCallTarget, RawInst, RawInstOp, RawNode, RawRegion, SELF_NAME,
};
use serde::de::{DeserializeOwned, Deserializer, Error};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet, VecDeque};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct HoleExpectation {
    pub target: String,
    pub hole_id: u32,
}

/// Fine-grained commuting CAS transaction for parallel multi-agent swarms.
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PatchTransaction {
    /// Optional strict module-wide compare-and-swap guard. `null` would be one that guards nothing.
    #[serde(
        default,
        deserialize_with = "given_text",
        skip_serializing_if = "Option::is_none"
    )]
    pub base_program_id: Option<String>,
    /// Per-alias CAS preconditions: `{"math.clamp": "#<old_hash>"}` or `{"new.fn": null}`.
    /// Concurrent agents modifying disjoint aliases commute automatically!
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub expect_aliases: BTreeMap<String, Option<String>>,
    /// Per-hole CAS preconditions asserting that `(target, hole_id)` is still an unfilled hole.
    #[serde(
        default,
        deserialize_with = "expectations",
        skip_serializing_if = "Vec::is_empty"
    )]
    pub expect_holes: Vec<HoleExpectation>,
    #[serde(deserialize_with = "operations")]
    pub operations: Vec<PatchOperation>,
    /// Whether to prune unaliased unreachable orphan nodes after applying the transaction (default: true).
    #[serde(default = "default_true")]
    pub gc: bool,
}

fn default_true() -> bool {
    true
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum PatchOperation {
    /// Upsert one declaration (convenience single-item form).
    Upsert {
        declaration: Value,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Upsert a batch of declarations (supports mutually-recursive SCCs).
    UpsertBatch {
        declarations: Vec<Value>,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Surgically fill a typed hole `?hole_id` inside `target` without re-emitting the declaration!
    FillHole {
        target: String,
        hole_id: u32,
        #[serde(default)]
        insts: Vec<Value>,
        result: Value,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Surgically replace one basic block inside `(target, region, block)`.
    PatchBlock {
        target: String,
        #[serde(default = "default_body_region")]
        region: String,
        block: u32,
        replacement: Value,
        #[serde(default)]
        preserve_old_callers: bool,
    },
    /// Bind or repoint an alias to an existing node, given by its id or by another alias.
    SetAlias { alias: String, target: String },
    /// Remove an alias (and garbage-collect unreferenced nodes if `gc` is enabled). A test goes with its last name.
    RemoveAlias { alias: String },
}

fn default_body_region() -> String {
    "body".to_owned()
}

fn given_text<'de, D: Deserializer<'de>>(from: D) -> Result<Option<String>, D::Error> {
    String::deserialize(from).map(Some)
}

fn expectations<'de, D: Deserializer<'de>>(from: D) -> Result<Vec<HoleExpectation>, D::Error> {
    objects(from, "struct HoleExpectation")
}

fn operations<'de, D: Deserializer<'de>>(from: D) -> Result<Vec<PatchOperation>, D::Error> {
    objects(from, "internally tagged enum PatchOperation")
}

fn objects<'de, D: Deserializer<'de>, T: DeserializeOwned>(
    from: D,
    what: &str,
) -> Result<Vec<T>, D::Error> {
    let values = Vec::<Value>::deserialize(from)?;
    let read = values.into_iter().map(|value| object(value, what));
    read.collect::<Result<_, _>>().map_err(D::Error::custom)
}

/// Reads an object. `serde` alone would also take a list of its fields by their places.
fn object<T: DeserializeOwned>(value: Value, what: &str) -> Result<T, String> {
    if value.is_array() {
        return Err(format!("invalid type: sequence, expected {what}"));
    }
    serde_json::from_value(value).map_err(|e| e.to_string())
}

pub(crate) fn patch_from_value(value: Value) -> Result<PatchTransaction, String> {
    object(value, "struct PatchTransaction")
}

/// Reads a transaction. What no field of it would hold is refused, such as a misspelt guard.
pub fn read_patch(bytes: &[u8]) -> Result<PatchTransaction, Vec<Diagnostic>> {
    crate::wire::read_json(bytes)
        .and_then(patch_from_value)
        .map_err(|e| {
            vec![Diagnostic::error(
                "E_PATCH",
                format!("invalid patch transaction JSON: {e}"),
            )]
        })
}

/// Applies a semantic `PatchTransaction` to `base`, returning `(patched_module, modified_node_ids)`.
pub fn apply_patch(
    base: &Module,
    patch: &PatchTransaction,
) -> Result<(Module, BTreeSet<NodeId>), Vec<Diagnostic>> {
    // 1. Verify CAS guards before mutating anything
    if let Some(expected_prog) = &patch.base_program_id {
        let actual = base.program_id();
        if *expected_prog != actual {
            let digit = |b: u8| matches!(b, b'0'..=b'9' | b'a'..=b'f');
            let whole = expected_prog.len() == 64 && expected_prog.bytes().all(digit);
            let why = "patch base_program_id does not match loaded module";
            return Err(vec![Diagnostic::error(
                "E_BASE_MISMATCH",
                if whole {
                    why.to_owned()
                } else {
                    format!("{why}: write all 64 digits of the program id, as 'check --json' gives them")
                },
            )
            .detail("expected", expected_prog.clone())
            .detail("found", actual)]);
        }
    }

    let unknown = |alias: &&String| !base.aliases.contains_key(*alias);
    let wrong_names = patch.expect_aliases.keys().filter(unknown);
    let wrong_names: Vec<Diagnostic> = wrong_names
        .filter_map(|alias| Some(Diagnostic::error("E_PATCH", name_fault(alias, false)?)))
        .collect();
    if !wrong_names.is_empty() {
        return Err(wrong_names);
    }

    let mut cas_diags = Vec::new();
    for (alias, expected_opt) in &patch.expect_aliases {
        let actual_opt = base.aliases.get(alias).copied();
        match (expected_opt, actual_opt) {
            (None, None) => {}
            (None, Some(found)) => {
                cas_diags.push(
                    Diagnostic::error(
                        "E_CAS_MISMATCH",
                        format!("expected alias '{alias}' to be absent, but found #{found}"),
                    )
                    .detail("alias", alias.clone())
                    .detail("expected", Value::Null)
                    .detail("found", found.to_hex()),
                );
            }
            (Some(exp_str), None) => {
                cas_diags.push(
                    Diagnostic::error(
                        "E_CAS_MISMATCH",
                        format!("expected alias '{alias}' -> {exp_str}, but alias is missing"),
                    )
                    .detail("alias", alias.clone())
                    .detail("expected", exp_str.clone())
                    .detail("found", Value::Null),
                );
            }
            (Some(exp_str), Some(found)) => {
                match NodeId::from_hex(exp_str) {
                    Ok(exp_id) if exp_id == found => {}
                    Ok(exp_id) => {
                        cas_diags.push(
                        Diagnostic::error(
                            "E_CAS_MISMATCH",
                            format!("alias '{alias}' CAS mismatch: expected #{exp_id}, found #{found}"),
                        )
                        .detail("alias", alias.clone())
                        .detail("expected", exp_id.to_hex())
                        .detail("found", found.to_hex()),
                    );
                    }
                    Err(e) => cas_diags.push(Diagnostic::error("E_PATCH", e)),
                }
            }
        }
    }

    for hexp in &patch.expect_holes {
        let Some(node) = base.resolve_node(&hexp.target) else {
            cas_diags.push(
                Diagnostic::error(
                    "E_CAS_MISMATCH",
                    format!("expect_holes target '{}' does not exist", hexp.target),
                )
                .detail("target", hexp.target.clone()),
            );
            continue;
        };
        let has_hole = node.regions().into_iter().any(|(_, r)| {
            r.blocks.iter().any(|b| {
                b.insts.iter().any(
                    |i| matches!(i.op, InstOp::Hole { hole_id, .. } if hole_id == hexp.hole_id),
                )
            })
        });
        if !has_hole {
            cas_diags.push(
                Diagnostic::error(
                    "E_CAS_MISMATCH",
                    format!(
                        "expected unfilled hole ?{} in '{}', but hole is absent or already filled",
                        hexp.hole_id, hexp.target
                    ),
                )
                .detail("target", hexp.target.clone())
                .detail("hole_id", hexp.hole_id),
            );
        }
    }

    if !cas_diags.is_empty() {
        return Err(cas_diags);
    }

    // 2. Apply operations sequentially on a working clone
    let mut module = base.clone();
    let mut done = Done::default();

    for op in &patch.operations {
        let upkeep = |&preserve_old_callers: &bool| Upkeep {
            preserve_old_callers,
            gc: patch.gc,
        };
        match op {
            PatchOperation::Upsert {
                declaration,
                preserve_old_callers,
            } => apply_upsert_batch(
                &mut module,
                "upsert",
                std::slice::from_ref(declaration),
                upkeep(preserve_old_callers),
                &mut done,
            )?,
            PatchOperation::UpsertBatch {
                declarations,
                preserve_old_callers,
            } => apply_upsert_batch(
                &mut module,
                "upsert_batch",
                declarations,
                upkeep(preserve_old_callers),
                &mut done,
            )?,
            PatchOperation::FillHole {
                target,
                hole_id,
                insts,
                result,
                preserve_old_callers,
            } => apply_fill_hole(
                &mut module,
                target,
                *hole_id,
                insts,
                result,
                upkeep(preserve_old_callers),
                &mut done,
            )?,
            PatchOperation::PatchBlock {
                target,
                region,
                block,
                replacement,
                preserve_old_callers,
            } => apply_patch_block(
                &mut module,
                target,
                (region, *block),
                replacement,
                upkeep(preserve_old_callers),
                &mut done,
            )?,
            PatchOperation::SetAlias { alias, target } => {
                if let Some(why) = name_fault(alias, false) {
                    return Err(vec![Diagnostic::error("E_PATCH", why)]);
                }
                let node = module.resolve_node(target).ok_or_else(|| {
                    vec![Diagnostic::error(
                        "E_PATCH_TARGET",
                        format!("set_alias target '{target}' not found"),
                    )]
                })?;
                if alias == "self" && node.kind == NodeKind::Fn {
                    return Err(vec![Diagnostic::error("E_PATCH", SELF_NAME)]);
                }
                let id = node.id;
                if let Some(&before) = done.before.get(target).filter(|before| **before != id) {
                    let why = two_meanings(&module, target, id, before);
                    return Err(vec![Diagnostic::error("E_PATCH", why)]);
                }
                done.give(&[alias])?;
                let old_id = module.aliases.insert(alias.clone(), id);
                let moved = old_id.filter(|old| *old != id);
                done.before.extend(moved.map(|old| (alias.clone(), old)));
                done.touched.insert(id);
                if patch.gc {
                    drop_unnamed_test(&mut module, old_id);
                }
            }
            PatchOperation::RemoveAlias { alias } => {
                let old_id = module.aliases.remove(alias);
                if old_id.is_none() {
                    return Err(vec![Diagnostic::error(
                        "E_PATCH_TARGET",
                        format!("cannot remove missing alias '{alias}'"),
                    )]);
                }
                if patch.gc {
                    drop_unnamed_test(&mut module, old_id);
                }
            }
        }
    }

    if patch.gc {
        gc_unreachable(&mut module);
    }
    let in_circles = module.nodes.values().filter(|n| !n.scc_members.is_empty());
    let unnamed = in_circles.filter(|n| module.primary_alias(&n.id).is_none());
    let lost: BTreeSet<String> = unnamed.map(|n| base.label(&n.id)).collect();
    if !lost.is_empty() {
        return Err(vec![Diagnostic::error(
            "E_PATCH",
            format!("functions that call each other in a circle each need a name, and this would leave none for the old {}: give it another one first, with set_alias", listed(lost)),
        )]);
    }
    let declarations = patch.operations.iter().flat_map(|op| match op {
        PatchOperation::Upsert { declaration, .. } => std::slice::from_ref(declaration),
        PatchOperation::UpsertBatch { declarations, .. } => declarations,
        _ => &[],
    });
    let measured = declarations.filter(|d| !d["dec"].is_null());
    let names = measured.filter_map(|d| d["bind"].as_str().or(d["name"].as_str()));
    let idle = idle_measures(&module, names);
    if !idle.is_empty() {
        return Err(idle);
    }

    // Edited tests and changed dependencies require a fresh whole-module proof.
    if !patch.operations.is_empty() || module.nodes.len() != base.nodes.len() {
        module.total_proven = false;
    }
    Ok((module, done.touched))
}

/// What the operations of a transaction have done so far.
#[derive(Default)]
struct Done {
    touched: BTreeSet<NodeId>,
    /// The names that they have given.
    given: BTreeSet<String>,
    /// What these names stood for before `set_alias` gave them to something else.
    before: BTreeMap<String, NodeId>,
    /// The names of the functions in which they have changed something, with the regions and blocks.
    changed: BTreeMap<String, BTreeSet<(String, u32)>>,
}

impl Done {
    /// Of two functions under one name only the last one would stay, and with it no change of the first.
    fn give(&mut self, names: &[&str]) -> Result<(), Vec<Diagnostic>> {
        let mut twice = Vec::new();
        for &name in names {
            let why = if self.given.contains(name) {
                format!("this transaction gives the name '{name}' twice, and only the last one would count: give each name once")
            } else if self.changed.contains_key(name) {
                format!("this transaction changes '{name}' and then gives this name to another function, so the change would be lost: put the change behind it")
            } else {
                continue;
            };
            twice.push(Diagnostic::error("E_DUPLICATE", why).alias_opt(Some(name)));
        }
        if !twice.is_empty() {
            return Err(twice);
        }
        self.given.extend(names.iter().map(|&name| name.to_owned()));
        Ok(())
    }

    /// Notes a change of the block `at` in the function with these names, and tells whether it is the first one.
    fn change(&mut self, names: Vec<String>, (region, block): (&str, u32)) -> bool {
        let mut first = true;
        for name in names {
            let changed = self.changed.entry(name).or_default();
            first &= changed.insert((region.to_owned(), block));
        }
        first
    }
}

/// What becomes of the functions that call a replaced one, and of what is left without a name.
#[derive(Clone, Copy)]
struct Upkeep {
    preserve_old_callers: bool,
    gc: bool,
}

/// Why `target` can't be the target of a `set_alias`: it stands for `now`, but at the start of the transaction it stood for `before`.
fn two_meanings(module: &Module, target: &str, now: NodeId, before: NodeId) -> String {
    let short = |id: NodeId| format!("#{}", &id.to_hex()[..12]);
    let old = if module.nodes.contains_key(&before) {
        format!("'{}' for the one it stood for before", short(before))
    } else {
        "give the one it stood for before another name first".to_owned()
    };
    let kind = match module.nodes.get(&now).map(|node| node.kind) {
        Some(NodeKind::Test) => "test",
        _ => "function",
    };
    format!(
        "'{target}' stands for another {kind} since an earlier operation: write '{}' for that one, or {old}",
        short(now)
    )
}

/// Removes the test `id` if it has just lost its last name.
fn drop_unnamed_test(module: &mut Module, id: Option<NodeId>) {
    let Some(id) = id.filter(|id| module.primary_alias(id).is_none()) else {
        return;
    };
    let node = module.nodes.get(&id);
    if node.is_some_and(|n| n.kind == NodeKind::Test) {
        module.nodes.remove(&id);
        module.certs.remove(&id);
    }
}

/// `'a', 'b' and 3 more`
fn listed(names: impl IntoIterator<Item = String>) -> String {
    let names: Vec<String> = names.into_iter().map(|n| format!("'{n}'")).collect();
    match names.len() {
        0..=8 => names.join(", "),
        n => format!("{} and {} more", names[..8].join(", "), n - 8),
    }
}

fn apply_upsert_batch(
    module: &mut Module,
    op: &str,
    decls: &[Value],
    upkeep: Upkeep,
    done: &mut Done,
) -> Result<(), Vec<Diagnostic>> {
    let mut diags = Vec::new();
    let mut raw_nodes = Vec::with_capacity(decls.len());
    for d in decls {
        if let Some(rn) = parse_raw_node(d, &TypePool::default(), &mut diags) {
            raw_nodes.push(rn);
        }
    }
    let nameless =
        |rn: &RawNode| rn.kind == NodeKind::Fn && rn.bind.as_deref().unwrap_or("").is_empty();
    if diags.is_empty() && raw_nodes.iter().any(nameless) {
        diags.push(Diagnostic::error(
            "E_PATCH",
            format!("{op} needs 'bind': nothing could call a function without a name"),
        ));
    }
    if diags.is_empty() {
        for rn in &raw_nodes {
            idle_parts(rn, &mut diags);
        }
    }
    if !diags.is_empty() {
        return Err(diags);
    }
    let names = raw_nodes.iter().filter_map(|rn| rn.bind.as_deref());
    done.give(&names.collect::<Vec<_>>())?;
    put_declarations(module, raw_nodes, upkeep, &mut done.touched)
}

/// The names of one function: those that an operation gives, and the others.
#[derive(Default)]
struct Names {
    given: Vec<String>,
    others: Vec<String>,
}

/// Puts `given` into the module under their names. What calls such a name is built again together with them, and what calls that, as if the
/// whole text had been edited and compiled. Another name of a replaced function stays with the old one. The module doesn't keep which of
/// its names a caller meant, so then the callers have to be given too.
fn put_declarations(
    module: &mut Module,
    mut given: Vec<RawNode>,
    upkeep: Upkeep,
    touched: &mut BTreeSet<NodeId>,
) -> Result<(), Vec<Diagnostic>> {
    // What is wrong with the given ones is said without their callers.
    let mut alone = Module::new(String::new());
    alone.aliases.clone_from(&module.aliases);
    integrate_raw_nodes(&mut alone, given.clone())?;

    let binds: BTreeSet<String> = given.iter().filter_map(|n| n.bind.clone()).collect();
    let mut names: BTreeMap<NodeId, Names> = BTreeMap::new();
    for (name, id) in &module.aliases {
        let names = names.entry(*id).or_default();
        if binds.contains(name) {
            names.given.push(name.clone());
        } else {
            names.others.push(name.clone());
        }
    }
    // The name of what replaces the function `id` under all of its names.
    let heir = |id: &NodeId| match names.get(id) {
        Some(names) if names.others.is_empty() => names.given.first(),
        _ => None,
    };

    let count = given.len();
    let mut callers: BTreeMap<NodeId, Vec<NodeId>> = BTreeMap::new();
    let mut rebuilt = BTreeSet::new();
    let mut by_id = Vec::new();
    if !upkeep.preserve_old_callers {
        for (id, node) in module.nodes.iter().filter(|(id, _)| heir(id).is_none()) {
            for callee in node.dependencies().into_iter().filter(|c| c != id) {
                callers.entry(callee).or_default().push(*id);
            }
        }
        let renamed = names.iter().filter(|(_, names)| !names.given.is_empty());
        let mut queue: Vec<NodeId> = renamed.map(|(id, _)| *id).collect();
        while let Some(id) = queue.pop() {
            for caller in callers.get(&id).into_iter().flatten() {
                if rebuilt.insert(*caller) {
                    queue.push(*caller);
                }
            }
        }

        // How the functions that are built now call what was `id`.
        let called = |id: NodeId| match (heir(&id), names.get(&id)) {
            (Some(name), _) => RawCallTarget::Alias(name.clone()),
            _ if !rebuilt.contains(&id) => RawCallTarget::Node(id),
            (_, Some(names)) => RawCallTarget::Alias(names.others[0].clone()),
            _ => RawCallTarget::Alias(format!("#{id}")),
        };
        for node in &mut given {
            let bind = node.bind.clone();
            for target in node.calls_mut() {
                match target {
                    RawCallTarget::Node(id) if heir(id).is_some() => {
                        by_id.push((bind.clone(), *id));
                    }
                    RawCallTarget::Node(id) => *target = called(*id),
                    RawCallTarget::Alias(name) if !binds.contains(name) => {
                        *target = called(module.aliases[name]);
                    }
                    _ => {}
                }
            }
        }
        for id in &rebuilt {
            let node = &module.nodes[id];
            let bind = match names.get(id) {
                Some(names) => Some(names.others[0].clone()),
                None if node.kind == NodeKind::Test => None,
                None => Some(format!("#{id}")),
            };
            given.push(RawNode::from_node(node, bind, |target| match target {
                CallTarget::Node(id) => called(*id),
                CallTarget::Scc(k) => called(node.scc_members[*k as usize]),
                CallTarget::SelfNode => RawCallTarget::SelfNode,
            }));
        }
    }

    let new_ids = integrate_raw_nodes(module, given)?;
    touched.extend(&new_ids[..count]);
    let rebuilt: BTreeMap<NodeId, NodeId> = rebuilt
        .into_iter()
        .zip(new_ids[count..].iter().copied())
        .collect();
    for (id, new_id) in &rebuilt {
        if id != new_id {
            touched.insert(*new_id);
        }
        module.aliases.remove(&format!("#{id}"));
        for name in names.get(id).into_iter().flat_map(|names| &names.others) {
            module.aliases.insert(name.clone(), *new_id);
        }
    }
    let replaced = names.keys().filter(|id| heir(id).is_some());
    for id in replaced.chain(rebuilt.keys()) {
        let node = module.nodes.get(id);
        let unnamed_test = upkeep.gc && node.is_some_and(|n| n.kind == NodeKind::Test);
        if (unnamed_test || !upkeep.preserve_old_callers) && !new_ids.contains(id) {
            module.nodes.remove(id);
            module.certs.remove(id);
        }
    }

    // A caller of a function whose names stand for different ones now, unless nothing uses this caller.
    let used = reachable(module);
    let mut faults = BTreeSet::new();
    for (id, names) in &names {
        let all: BTreeSet<String> = (names.given.iter().chain(&names.others).cloned()).collect();
        let now: BTreeSet<NodeId> = all.iter().map(|name| module.aliases[name]).collect();
        if now.len() < 2 {
            continue;
        }
        let unsure: BTreeSet<String> = (callers.get(id).into_iter().flatten())
            .map(|caller| &rebuilt[caller])
            .filter(|caller| !upkeep.gc || used.contains(caller))
            .map(|caller| module.label(caller))
            .collect();
        if !unsure.is_empty() {
            faults.insert(format!(
                "{} are one function in this module, because their code was the same, so it can't tell which of these names is meant in {}: give the callers in the same upsert_batch as {}, or say \"preserve_old_callers\": true, which leaves them as they are",
                listed(all),
                listed(unsure),
                listed(names.given.clone()),
            ));
        }
    }
    for (bind, id) in by_id {
        if heir(&id).is_some_and(|name| module.aliases[name] != id) {
            faults.insert(format!(
                "{} calls #{} by its id, but this operation replaces that function: call the new one by its name, or say \"preserve_old_callers\": true, which keeps the old one",
                bind.map_or("a test".to_owned(), |name| format!("'{name}'")),
                &id.to_hex()[..12],
            ));
        }
    }
    if faults.is_empty() {
        Ok(())
    } else {
        let fault = |text| Diagnostic::error("E_PATCH", text);
        Err(faults.into_iter().map(fault).collect())
    }
}

/// The names that an operation on `target` means, which leads to the function `id`: this one, or all of them when it is an id.
fn names_meant(module: &Module, target: &str, id: NodeId) -> Vec<String> {
    if module.aliases.contains_key(target) {
        return vec![target.to_owned()];
    }
    let named = module.aliases.iter().filter(|(_, named)| **named == id);
    named.map(|(name, _)| name.clone()).collect()
}

/// Puts `new` in the place of the function `id`: under the name `target`, or under all of its names when `target` is an id.
fn replace_node(
    module: &mut Module,
    target: &str,
    id: NodeId,
    mut new: RawNode,
    upkeep: Upkeep,
    touched: &mut BTreeSet<NodeId>,
) -> Result<(), Vec<Diagnostic>> {
    let mut names = names_meant(module, target, id);
    for call in new.calls_mut() {
        if matches!(call, RawCallTarget::Alias(name) if names.contains(name)) {
            *call = RawCallTarget::SelfNode;
        }
    }
    let nameless = names.is_empty().then(|| format!("#{id}"));
    if let Some(name) = &nameless {
        if upkeep.preserve_old_callers {
            let message = format!(
                "function #{} has no name, so with \"preserve_old_callers\": true nothing would use the changed one: leave that out, or give the function a name with set_alias first",
                &id.to_hex()[..12]
            );
            return Err(vec![Diagnostic::error("E_PATCH", message)]);
        }
        module.aliases.insert(name.clone(), id);
        names.push(name.clone());
    }
    let named = |name| RawNode {
        bind: Some(name),
        ..new.clone()
    };
    put_declarations(
        module,
        names.into_iter().map(named).collect(),
        upkeep,
        touched,
    )?;
    if let Some(name) = &nameless {
        module.aliases.remove(name);
    }
    Ok(())
}

/// Refuses the call of a name that nothing has.
fn check_call(module: &Module, inst: &RawInst) -> Result<(), Diagnostic> {
    match &inst.op {
        RawInstOp::Call(RawCallTarget::Alias(alias), _) if !module.aliases.contains_key(alias) => {
            Err(Diagnostic::error(
                "E_NAME",
                format!("unknown function alias '@{alias}'"),
            ))
        }
        _ => Ok(()),
    }
}

/// The function that an operation edits, as a declaration.
fn edited_node(
    module: &Module,
    target: &str,
    op: &str,
    in_group: &str,
) -> Result<(NodeId, RawNode), Vec<Diagnostic>> {
    let Some(node) = module.resolve_node(target) else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("{op} target '{target}' not found"),
        )]);
    };
    if !node.scc_members.is_empty() {
        return Err(vec![Diagnostic::error("E_PATCH", in_group)]);
    }
    let raw = RawNode::from_node(node, None, |call| match call {
        CallTarget::Node(id) => RawCallTarget::Node(*id),
        CallTarget::Scc(k) => RawCallTarget::Scc(*k),
        CallTarget::SelfNode => RawCallTarget::SelfNode,
    });
    Ok((node.id, raw))
}

fn apply_fill_hole(
    module: &mut Module,
    target: &str,
    target_hole_id: u32,
    wire_insts: &[Value],
    result_val: &Value,
    upkeep: Upkeep,
    done: &mut Done,
) -> Result<(), Vec<Diagnostic>> {
    let (id, mut node) = edited_node(
        module,
        target,
        "fill_hole",
        "fill_hole on a mutual-recursion SCC member requires upsert_batch",
    )?;
    let result_op = parse_operand(result_val).map_err(|e| {
        vec![Diagnostic::error(
            "E_PATCH",
            format!("fill_hole result: {e}"),
        )]
    })?;
    let mut insts = Vec::with_capacity(wire_insts.len() + 1);
    for iv in wire_insts {
        let inst = parse_raw_inst(iv, &TypePool::default())
            .map_err(|e| vec![Diagnostic::error("E_PATCH", format!("fill_hole inst: {e}"))])?;
        check_call(module, &inst).map_err(|d| vec![d])?;
        insts.push(inst);
    }

    let unread = if node.kind == NodeKind::Test {
        unread_truths(&RawRegion {
            blocks: vec![RawBlock {
                params: Vec::new(),
                is_loop: false,
                inv: None,
                dec: None,
                insts: insts.clone(),
                term: Terminator::Ret(result_op.clone()),
            }],
        })
    } else {
        Vec::new()
    };
    let hole = |inst: &RawInst| matches!(inst.op, RawInstOp::Resolved(InstOp::Hole { hole_id, .. }) if hole_id == target_hole_id);
    let mut found = None;
    for (name, region) in [
        ("dec", &mut node.dec),
        ("pre", &mut node.pre),
        ("post", &mut node.post),
        ("body", &mut node.body),
    ] {
        let blocks = region.iter_mut().flat_map(|region| &mut region.blocks);
        for (n, block) in (0..).zip(blocks) {
            if let (None, Some(pos)) = (&found, block.insts.iter().position(hole)) {
                found = Some(((name, n), pos, block));
            }
        }
    }
    let Some((place, pos, block)) = found else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("hole ?{target_hole_id} not found in '{target}'"),
        )]);
    };
    let names = names_meant(module, target, id);
    let idle: Vec<Diagnostic> = unread
        .into_iter()
        .map(|(_, register, op)| {
            let at = Coord::inst(place.0, place.1, register, op);
            let who = names.first().map(String::as_str);
            discard(register).alias_opt(who).at_coord(at)
        })
        .collect();
    if !idle.is_empty() {
        return Err(idle);
    }
    // The register of the hole gets the result.
    insts.push(RawInst {
        dst: block.insts[pos].dst,
        op: RawInstOp::Resolved(InstOp::Copy(result_op)),
    });
    block.insts.splice(pos..=pos, insts);
    done.change(names, place);
    replace_node(module, target, id, node, upkeep, &mut done.touched)
}

fn apply_patch_block(
    module: &mut Module,
    target: &str,
    (region_name, block_idx): (&str, u32),
    replacement: &Value,
    upkeep: Upkeep,
    done: &mut Done,
) -> Result<(), Vec<Diagnostic>> {
    let (id, mut node) = edited_node(
        module,
        target,
        "patch_block",
        "patch_block on mutual-recursion SCC member requires upsert_batch",
    )?;
    let alias = match module.aliases.get_key_value(target) {
        Some((name, _)) => Some(name.as_str()),
        None => module.primary_alias(&id),
    };
    let mut diags = Vec::new();
    let Some(new_block) = parse_raw_block(
        replacement,
        region_name,
        block_idx,
        alias,
        &TypePool::default(),
        &mut diags,
    ) else {
        return Err(diags);
    };
    for inst in &new_block.insts {
        check_call(module, inst)
            .map_err(|d| vec![d.at_coord(Coord::inst(region_name, block_idx, inst.dst, "call"))])?;
    }

    let region_slot: &mut Option<RawRegion> = match region_name {
        "body" => &mut node.body,
        "pre" => &mut node.pre,
        "post" => &mut node.post,
        "dec" => &mut node.dec,
        other => {
            return Err(vec![Diagnostic::error(
                "E_PATCH",
                format!("unknown region '{other}'"),
            )])
        }
    };
    let Some(reg) = region_slot else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!("node '{target}' does not have region '{region_name}'"),
        )]);
    };
    let Some(slot) = reg.blocks.get_mut(block_idx as usize) else {
        return Err(vec![Diagnostic::error(
            "E_PATCH_TARGET",
            format!(
                "block b{block_idx} out of range in '{target}#{region_name}' (len {})",
                reg.blocks.len()
            ),
        )]);
    };
    *slot = new_block;
    if !done.change(names_meant(module, target, id), (region_name, block_idx)) {
        let why = format!("this transaction changes 'b{block_idx}' twice, and only the last change would count: change each block once");
        return Err(vec![Diagnostic::error("E_DUPLICATE", why)
            .alias_opt(alias)
            .at_coord(Coord::block(region_name, block_idx))]);
    }
    if node.kind == NodeKind::Test {
        let unread = unread_truths(reg).into_iter();
        let idle: Vec<Diagnostic> = unread
            .filter(|(block, ..)| *block == block_idx as usize)
            .map(|(_, register, op)| {
                let place = Coord::inst(region_name, block_idx, register, op);
                discard(register).alias_opt(alias).at_coord(place)
            })
            .collect();
        if !idle.is_empty() {
            return Err(idle);
        }
    }
    replace_node(module, target, id, node, upkeep, &mut done.touched)
}

/// The nodes that the names and the tests of a module lead to.
fn reachable(module: &Module) -> BTreeSet<NodeId> {
    let tests = module
        .nodes
        .iter()
        .filter(|(_, n)| n.kind == NodeKind::Test);
    let mut queue: Vec<NodeId> = module.aliases.values().copied().collect();
    queue.extend(tests.map(|(id, _)| *id));
    let mut reached = BTreeSet::new();
    while let Some(id) = queue.pop() {
        if reached.insert(id) {
            if let Some(node) = module.nodes.get(&id) {
                queue.extend(node.dependencies());
                queue.extend(&node.scc_members);
            }
        }
    }
    reached
}

/// Garbage-collects unaliased non-test nodes unreachable from any alias or test root.
pub fn gc_unreachable(module: &mut Module) {
    let reachable = reachable(module);
    module.nodes.retain(|id, _| reachable.contains(id));
    module.certs.retain(|id, _| reachable.contains(id));
}

/// Computes the transitive reverse-impact set of `Test` `NodeId`s affected by `seed_nodes`.
pub fn affected_test_ids(module: &Module, seed_nodes: &BTreeSet<NodeId>) -> BTreeSet<NodeId> {
    let mut reverse_deps: BTreeMap<NodeId, BTreeSet<NodeId>> = BTreeMap::new();
    for (&id, node) in &module.nodes {
        for dep in node.dependencies() {
            reverse_deps.entry(dep).or_default().insert(id);
        }
    }

    let mut visited = seed_nodes.clone();
    let mut queue: VecDeque<NodeId> = seed_nodes.iter().copied().collect();
    while let Some(curr) = queue.pop_front() {
        if let Some(callers) = reverse_deps.get(&curr) {
            for &caller in callers {
                if visited.insert(caller) {
                    queue.push_back(caller);
                }
            }
        }
    }

    visited
        .into_iter()
        .filter(|id| {
            module
                .nodes
                .get(id)
                .is_some_and(|n| n.kind == NodeKind::Test)
        })
        .collect()
}

pub fn graph(module: &Module) -> Value {
    let regions = module.nodes.values().flat_map(Node::regions);
    let insts = regions.flat_map(|(_, region)| region.blocks.iter().flat_map(|b| &b.insts));
    let holes = insts
        .filter(|inst| matches!(inst.op, InstOp::Hole { .. }))
        .count();
    let nodes: Vec<Value> = module
        .nodes
        .values()
        .map(|node| {
            let deps: Vec<String> = node
                .dependencies()
                .into_iter()
                .map(|d| d.to_hex())
                .collect();
            let aliases: Vec<&str> = module
                .aliases
                .iter()
                .filter_map(|(a, id)| (*id == node.id).then_some(a.as_str()))
                .collect();
            json!({
                "node_id": node.id.to_hex(),
                "aliases": aliases,
                "kind": node.kind.as_str(),
                "partial": node.has_holes(),
                "dependencies": deps,
                "certificate": module.certificate_reply(&node.id),
            })
        })
        .collect();

    let aliases: serde_json::Map<String, Value> = module
        .aliases
        .iter()
        .map(|(k, v)| (k.clone(), json!(v.to_hex())))
        .collect();

    json!({
        "program_id": module.program_id(),
        "partial": holes > 0,
        "hole_count": holes,
        "aliases": aliases,
        "nodes": nodes,
    })
}

pub fn query(module: &Module, target: &str) -> Result<Value, Diagnostic> {
    let Some(node) = module.resolve_node(target) else {
        return Err(Diagnostic::error(
            "E_QUERY_TARGET",
            format!("unknown alias or NodeId '{target}'"),
        )
        .detail("target", target));
    };

    let direct_deps: Vec<Value> = node
        .dependencies()
        .into_iter()
        .filter_map(|dep_id| {
            let dep = module.nodes.get(&dep_id)?;
            Some(json!({
                "node_id": dep_id.to_hex(),
                "alias": module.primary_alias(&dep_id),
                "in": dep.params.iter().map(|t| t.to_json()).collect::<Vec<_>>(),
                "out": dep.return_type.to_json(),
                "eff": crate::ir::effect_names(&dep.effects),
            }))
        })
        .collect();

    let direct_dependents: Vec<Value> = module
        .nodes
        .values()
        .filter(|other| other.dependencies().contains(&node.id))
        .map(|other| {
            json!({
                "node_id": other.id.to_hex(),
                "alias": module.primary_alias(&other.id),
                "kind": other.kind.as_str(),
            })
        })
        .collect();

    let affected: Vec<Value> = affected_test_ids(module, &BTreeSet::from([node.id]))
        .into_iter()
        .map(|tid| {
            json!({
                "node_id": tid.to_hex(),
                "alias": module.primary_alias(&tid),
            })
        })
        .collect();

    let node_holes: Vec<Value> = extract_holes(module)?
        .into_iter()
        .filter(|h| h.node_id == node.id.to_hex())
        .map(|h| serde_json::to_value(h).unwrap())
        .collect();

    let mut shown = node_to_json(node, module);
    if !node.scc_members.is_empty() {
        let members = node.scc_members.iter().map(|id| id.to_hex());
        shown["scc"] = members.collect();
    }

    Ok(json!({
        "program_id": module.program_id(),
        "node": shown,
        "dependencies": direct_deps,
        "direct_dependents": direct_dependents,
        "affected_tests": affected,
        "holes": node_holes,
        "certificate": module.certificate_reply(&node.id),
    }))
}

pub fn language_schema() -> Value {
    let effects: Vec<&str> = Effect::ALL.iter().map(|e| e.as_str()).collect();
    let beacon_contexts: Value =
        serde_json::from_str(include_str!("../native/standalone/operators.json"))
            .expect("valid Beacon operator contexts");
    json!({
        "language": "BAIFAI",
        "language_version": "2.0.0",
        "ir_version": IR_VERSION,
        "binary_format_version": FORMAT_VERSION,
        "module_extension": ".bf",
        "wire_extension": ".bf2.json",
        "compact_wire_extension": ".bfc",
        "paradigm": [
            "flat_typed_ssa",
            "compact_prefix_wire_bfc",
            "zero_crash_proof_carrying_total_mode",
            "block_parameters",
            "alpha_invariant_content_addressed_sccs",
            "first_class_typed_holes",
            "two_tier_smt_counterexample_verification",
            "dependency_footprint_commuting_cas_patches",
            "register_vm_failure_witnesses"
        ],
        "binary": {
            "magic_hex": "4241494641490002",
            "endianness": "little",
            "header_bytes": 48,
            "flags": {
                "PARTIAL": "0x0001",
                "HAS_CERTS": "0x0002",
                "TOTAL_PROVEN": "0x0004"
            },
            "sections": [
                "type_table",
                "constant_pools",
                "sorted_node_table_by_32b_sha256",
                "sorted_alias_directory",
                "optional_verification_certificates"
            ],
            "maximum_module_bytes": MAX_MODULE_BYTES
        },
        "types": {
            "primitives": ["unit", "bool", "i64", "bytes", "str"],
            "compound": [
                {"tuple": ["T0", "T1"]},
                {"sum": ["T0", "T1"]},
                {"list": "T"},
                {"map": ["K", "V"]}
            ]
        },
        "operands": {
            "inline_literals": ["null (unit)", "true | false (bool)", "signed 64-bit integer (i64)"],
            "param": "$0..$N",
            "post_return": "$ret",
            "block_param": "^0..^M",
            "ssa_reg": "%0..%R"
        },
        "opcodes": [
            "const_str", "const_bytes", "copy",
            "add", "sub", "mul", "div", "mod", "neg",
            "wadd", "wsub", "wmul", "bit_and", "bit_or", "bit_xor", "shl", "shr", "ushr",
            "eq", "ne", "lt", "le", "gt", "ge",
            "not", "and", "or", "sel",
            "tup", "proj", "inj",
            "str_len", "bytes_len", "str_concat", "bytes_concat", "str_slice", "bytes_slice", "byte_at", "str_to_bytes", "bytes_to_str",
            "list_new", "list_of", "list_len", "list_push", "list_get", "list_set",
            "map_new", "map_len", "map_get", "map_put", "map_del", "map_keys",
            "call", "call_self", "call_scc",
            "emit", "clock_now", "rand_i64", "fs_read", "net_call",
            "fs_write", "fs_rename", "fs_remove",
            "assert", "hole"
        ],
        "terminators": ["ret", "jmp", "br", "match", "trap"],
        "effects": effects,
        "contracts": {
            "pre": "pure bool region over $0..$N",
            "post": "pure bool region over $0..$N and $ret",
            "dec": "pure i64 termination measure; must satisfy 0 <= next < prev across recursive/loop back-edges"
        },
        "verification": {
            "tier_1": [
                "native-exhaustive",
                "native-dbm-zone",
                "native-adt-cfg-scalarizer",
                "native-structural-induction",
                "native-measure-induction",
                "native-adversary"
            ],
            "tier_2": "SMT-LIB 2.6 QF_BV (--emit-smt2); a solver may propose a counterexample, never a proof",
            "certificates": ["proven", "bounded_pass", "refuted", "claimed"],
            "claimed": "stored in the file, not checked in this run; see `verdict`",
            "strict_total_gate": "baifai build-total / baifai check --strict-total (embeds FLAG_TOTAL_PROVEN = 0x0004)"
        },
        "beacon_operator_contexts": beacon_contexts,
        "compact_wire_intrinsics": [
            "type", "adt", "fn[T]", "fn 0..8:e", "bits", "putbits",
            "packed", "bitstruct", "field", "putfield", "field_offset", "b2i",
            "txn", "txn_result", "txn_reason", "cas", "newer", "case", "get_or",
            "sadd", "ssub", "smul", "sdiv_or", "smod_or", "clamp",
            "mul_shr", "mul_shr_q12", "i64_to_str", "u8_list_to_bytes", "bytes_rep",
            "pack4", "lane4", "swar_dot4", "swar_lerp4", "rescale",
            "range", "map", "filter", "fold", "foldi", "tabulate", "scan", "cata", "bi", "?", "|>",
            "!bf2p", "!rec", "!tbl", "!codec", "!fsm", "!use", "!tag", "upd"
        ],
        "patch_operations": [
            "upsert",
            "upsert_batch",
            "fill_hole",
            "patch_block",
            "set_alias",
            "remove_alias"
        ],
        "commands": [
            "schema", "assemble", "build-total", "compact", "check", "inspect", "holes",
            "verify", "faults", "run", "trace", "query", "graph",
            "patch", "commit", "serve", "sync", "evolve", "bootstrap", "self-build", "bindgen",
            "app-build", "app-serve"
        ],
        "self_hosting": {
            "source": "compiler/compiler.bf2.json",
            "bootstrap": "baifai bootstrap --output-stage2 target/baifai/compiler.bf --json",
            "build": "baifai self-build SOURCE.bf2.json OUTPUT.bf --json",
            "input": "flat_ssa_json",
            "compact_frontend": "host lowering (.bfc), mandatory guest compilation and byte comparison",
            "emit_source": "baifai inspect MODULE.bf --source",
            "type_pool": "zero-based integer references in type positions to closed structural types",
            "host_only": ["bfc_lowering", "genes", "proof_generation"],
            "compiler_entrypoint": "selfhost.compile_wire_to_bf"
        },
        "candidate_evaluation": {
            "method": "eval_candidates",
            "required": ["candidates"],
            "options": ["workspace","verify","require_proven","allow_partial"],
            "result": ["base_program_id","best_candidate_index","best_transaction","rankings"],
            "requires_unchanged_nonempty_tests": true
        },
        "evolution_protocol": {
            "selection": "safety_clamped_thompson_sampling",
            "promotion": "evolve gate --population PATH",
            "discovery": "schema --compact",
            "default_safety_floor": 0.75,
            "anti_sybil_weighting": "min(5.0, sqrt(k)) per authenticated identity per epoch",
            "gene_classes": ["prelude", "verifier_tactic", "wire_extension"],
            "token_benchmark": {
                "command": "baifai evolve compare PLAN.json RESULTS.json --json",
                "metric": "all_input_and_output_tokens_including_failures_per_success",
                "meters": ["provider_usage", "visible_text"],
                "protocol": "bench/README.md",
                "advisory_only": true
            },
            "lateral_transfer": "automated pairwise crossover of compatible active genes",
            "final_session_cycle": "baifai evolve report MODULE.bf"
        },
        "default_runtime_limits": {
            "max_steps": 100000,
            "max_depth": 1000
        }
    })
}

/// Derives a minimal token-budgeted signature and operator guide directly from
/// `language_schema()` for a target task profile. All but `first`, a frozen note of 25 bytes, are programs that
/// pass the strict gate.
pub fn profile_guide(profile: &str) -> Result<Value, Diagnostic> {
    let schema = language_schema();
    let intrinsics: BTreeSet<&str> = schema["compact_wire_intrinsics"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect();
    let opcodes: BTreeSet<&str> = schema["opcodes"]
        .as_array()
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .collect();

    let check = |need_intr: &[&str], need_ops: &[&str]| -> Result<(), Diagnostic> {
        for k in need_intr {
            if !intrinsics.contains(k) {
                return Err(Diagnostic::error(
                    "E_SCHEMA_DRIFT",
                    format!("profile '{profile}' requires missing compact intrinsic '{k}'"),
                ));
            }
        }
        for op in need_ops {
            if !opcodes.contains(op) {
                return Err(Diagnostic::error(
                    "E_SCHEMA_DRIFT",
                    format!("profile '{profile}' requires missing core opcode '{op}'"),
                ));
            }
        }
        Ok(())
    };

    let guide = match profile {
        "first" => {
            check(&["fn 0..8:e", "clamp", "sadd"], &["add"])?;
            "fn f 2:(sadd $0 $1) clamp"
        }
        "int" => {
            check(
                &[
                    "fn 0..8:e",
                    "clamp",
                    "sadd",
                    "sdiv_or",
                    "bits",
                    "putbits",
                    "range",
                    "fold",
                ],
                &["add", "sub", "mul", "lt", "eq", "and", "or", "sel"],
            )?;
            concat!(
                "fn g(I I I)->I:(sadd $0 (smul $1 $2))\n",
                "fn f(I)->I:(fold (range 0 9) 0 @g $0)\n",
                "; g gets acc,item,extra. < == & | if clamp sdiv_or bits",
            )
        }
        "adt" => {
            check(
                &[
                    "adt", "?", "|>", "cata", "map", "filter", "fold", "tabulate", "scan",
                ],
                &["tup", "proj", "inj"],
            )?;
            concat!(
                "adt E = Lit(I) | Add(E E)\n",
                "fn sum(E)->I:(cata $0 0 ((Lit x) x) ((Add a b) (sadd a b)))\n",
                "fn half(I)->R<S,I>:(if (== (% $0 2) 0) (ok (/ $0 2)) (err \"odd\"))\n",
                "fn f(I)->R<S,I>:(|> (@half $0)? (sadd 1) ok)\n",
                "; tuple: type (* I S), value (tup 1 \"a\"), first field (.0 t)",
            )
        }
        "total" => {
            check(
                &[
                    "sadd", "ssub", "smul", "sdiv_or", "clamp", "bi", "cata", "range", "fold",
                ],
                &["assert"],
            )?;
            concat!(
                "fn f(I)->R<S,I> ! (match $ret ((_) true) ((v) (>= v 0))):(ok (clamp $0 0 99))\n",
                "; BigInt: (bi x) (bi+ a b) (bi* a b) (bi_to_str a)",
            )
        }
        "core" => {
            check(&[], &["add", "call", "tup", "proj", "inj", "hole"])?;
            r#"{"ir_version":2,"name":"m","type_pool":[{"sum":["str","i64"]}],"declarations":[{"k":"fn","bind":"f","in":["i64"],"out":0,"eff":[],"body":{"b":[{"p":[],"i":[[0,"inj",1,0,"$0"]],"t":["ret","%0"]}]}}]}"#
        }
        "game" => {
            check(
                &[
                    "!bf2p",
                    "!rec",
                    "!tbl",
                    "!codec",
                    "!fsm",
                    "!use",
                    "upd",
                    "swar_dot4",
                ],
                &["tup", "proj"],
            )?;
            concat!(
                "!bf2p m\n",
                "!rec R(x:I y:I)\n",
                "!fn f(R I)->R\n",
                "  %nx = sadd $0.x $1\n",
                "  ret (upd $0 x %nx)",
            )
        }
        "bitstruct" => {
            check(
                &["bitstruct", "field", "putfield", "field_offset", "b2i"],
                &["bit_and", "bit_or", "shl", "ushr", "sel"],
            )?;
            concat!(
                "bitstruct Pte((valid 0 1 B) (rw 1 1 B) (pfn 12 36))\n",
                "fn p(I)->I:(putfield Pte $0 valid true rw false)",
            )
        }
        "verify" => {
            check(&["clamp", "ssub"], &["le", "ge", "call_self"])?;
            "fn step(I)->I ~ $0 ? (>= $0 0) ! (== $ret 0):(if (<= $0 0) 0 (@step (- $0 1)))"
        }
        "meta" => {
            check(&["clamp", "sadd", "case"], &["add", "eq", "assert"])?;
            concat!(
                "!bf2 policy\n",
                "fn score(I I)->I:(sadd (clamp $0 0 500) $1)\n",
                "test t:(assert (== (@score 10 5) 15))",
            )
        }
        other => {
            return Err(Diagnostic::error(
                "E_PROFILE",
                format!(
                    "unknown schema guide profile '{other}' (expected first, int, adt, total, core, game, bitstruct, verify, or meta)"
                ),
            ));
        }
    };

    let structural_tokens = crate::compact::count_wire_tokens(guide);
    Ok(json!({
        "profile": profile,
        "derived_from_schema": true,
        "bytes": guide.len(),
        "structural_tokens": structural_tokens,
        "guide": guide,
    }))
}

/// Small discovery surface. Syntax metadata and the full lists come from the
/// canonical manifest, so agents can fetch details without a second vocabulary.
pub fn discovery_index(s: &Value) -> Value {
    json!({
        "language": s["language"],
        "version": s["language_version"],
        "ir": s["ir_version"],
        "formats": [".bfc",".bfp",".bf2.json",".bf"],
        "full": "schema",
        "guides": ["first", "int", "adt", "total", "core", "game"],
        "verify": ["build-total","run"],
        "types": ["unit","bool","i64","bytes","str","tuple","sum","list","map"],
        "ops": s["opcodes"],
        "compact": s["compact_wire_intrinsics"],
        "effects": s["effects"],
        "terms": s["terminators"],
        "edit": s["patch_operations"]
    })
}
