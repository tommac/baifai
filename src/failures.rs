//! Local regression inputs. Never turn a replay into a proof or an evolution vote.
use crate::diagnostic::{Coord, Diagnostic};
use crate::ir::{Effect, Module, Node, NodeId, NodeKind, Type, VerificationCert};
use crate::vm::{FnEvalOutcome, RuntimeValue as V, Vm, VmConfig};
use crate::wire::hex_to_bytes;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::BTreeMap;

const MAX_TRIALS: usize = 256;

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct FailureArchive {
    version: u32,
    source_program_id: String,
    cases: Vec<Case>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Case {
    node_id: NodeId,
    alias: Option<String>,
    params: Vec<Type>,
    result: Type,
    post: Value,
    failure_code: String,
    failure_node: Option<String>,
    coord: Option<Coord>,
    original: Vec<Value>,
    minimized: Vec<Value>,
    trials: usize,
}

// Prevent deleting the entry postcondition from turning a regression green.
// Calls to dependencies in this representation include their content IDs.
fn postcondition(module: &Module, node: &Node) -> Value {
    node.post
        .as_ref()
        .map(|post| crate::wire::region_to_json(post, module, node))
        .unwrap_or(Value::Null)
}

fn invalid(message: &str) -> Diagnostic {
    Diagnostic::error("E_FAILURE_CASE", message)
}

// VM operand reads assume checked types. Decode against the target signature,
// including payload types the generic JSON representation omits.
fn decode(ty: &Type, val: &Value) -> Option<V> {
    Some(match ty {
        Type::Unit if val.is_null() => V::Unit,
        Type::Bool => V::Bool(val.as_bool()?),
        Type::I64 => V::I64(val.as_i64()?),
        Type::Str => V::str(val.as_str()?.to_owned()),
        Type::Bytes => V::bytes(hex_to_bytes(val.get("bytes")?.as_str()?).ok()?),
        Type::Tuple(ts) => V::tuple(decode_fields(ts, val.get("tuple")?.as_array()?)?),
        Type::Sum(ts) => {
            let tag = u32::try_from(val.get("tag")?.as_u64()?).ok()?;
            V::sum(
                tag,
                ty.clone(),
                decode(ts.get(tag as usize)?, val.get("val")?)?,
            )
        }
        Type::List(t) => V::list(
            (**t).clone(),
            val.as_array()?
                .iter()
                .map(|x| decode(t, x))
                .collect::<Option<_>>()?,
        ),
        Type::Map(k, v) => {
            let mut items = BTreeMap::new();
            for pair in val.get("map")?.as_array()? {
                let [key, value] = pair.as_array()?.as_slice() else {
                    return None;
                };
                if items.insert(decode(k, key)?, decode(v, value)?).is_some() {
                    return None;
                }
            }
            V::map((**k).clone(), (**v).clone(), items)
        }
        _ => return None,
    })
}

fn decode_fields(types: &[Type], args: &[Value]) -> Option<Vec<V>> {
    if types.len() != args.len() {
        return None;
    }
    types.iter().zip(args).map(|(t, v)| decode(t, v)).collect()
}

fn evaluate(module: &Module, node: &Node, args: &[Value]) -> Option<FnEvalOutcome> {
    let values = decode_fields(&node.params, args)?;
    if values.iter().zip(args).any(|(v, raw)| v.to_json() != *raw) {
        return None;
    }
    let config = VmConfig {
        max_steps: 250_000,
        max_depth: 128,
        max_heap_bytes: Some(128 * 1024 * 1024),
        max_output_bytes: Some(0),
        ..VmConfig::pure_default()
    };
    Some(
        Vm::new(module, config, None)
            .eval_function_for_verify(node, values)
            .0,
    )
}

// Greedy, deterministic descent. Only accept reductions after executing the
// whole candidate. Fixed tuple fields, sum tags and map pairs retain their shape.
fn shrink(mut value: Value, accept: &mut dyn FnMut(Value) -> bool) -> Value {
    match &mut value {
        Value::Bool(true) if accept(json!(false)) => return json!(false),
        Value::Number(num) => {
            let mut x = i128::from(num.as_i64().expect("checked i64"));
            if x != 0 && accept(json!(0)) {
                return json!(0);
            }
            for bit in (0..64).rev() {
                let step = 1i128 << bit;
                if step < x.abs() {
                    let next = x - x.signum() * step;
                    if accept(json!(next as i64)) {
                        x = next;
                    }
                }
            }
            return json!(x as i64);
        }
        Value::String(s) => {
            let mut chars = s.chars().collect::<Vec<_>>();
            reduce_seq(&mut chars, &mut |xs| {
                accept(json!(xs.iter().collect::<String>()))
            });
            *s = chars.iter().collect();
        }
        Value::Array(items) => {
            reduce_seq(items, &mut |xs| accept(Value::Array(xs.to_vec())));
            shrink_fields(items, accept);
        }
        Value::Object(obj) if obj.contains_key("bytes") => {
            let mut bytes =
                hex_to_bytes(obj["bytes"].as_str().expect("checked bytes")).expect("checked hex");
            reduce_seq(&mut bytes, &mut |xs| {
                accept(V::bytes(xs.to_vec()).to_json())
            });
            return V::bytes(bytes).to_json();
        }
        Value::Object(obj) if obj.contains_key("tuple") => {
            let items = obj.get_mut("tuple").unwrap().as_array_mut().unwrap();
            shrink_fields(items, &mut |xs| accept(json!({"tuple":xs})));
        }
        Value::Object(obj) if obj.contains_key("map") => {
            let pairs = obj.get_mut("map").unwrap().as_array_mut().unwrap();
            reduce_seq(pairs, &mut |xs| accept(json!({"map":xs})));
            for i in 0..pairs.len() {
                let mut pair = pairs[i].as_array().unwrap().clone();
                shrink_fields(&mut pair, &mut |p| {
                    let mut next = pairs.clone();
                    next[i] = p;
                    accept(json!({"map":next}))
                });
                pairs[i] = Value::Array(pair);
            }
        }
        Value::Object(obj) if obj.contains_key("tag") => {
            let tag = obj["tag"].clone();
            let val = shrink(obj["val"].clone(), &mut |v| {
                accept(json!({"tag":tag,"val":v}))
            });
            obj.insert("val".to_owned(), val);
        }
        _ => {}
    }
    value
}

fn shrink_fields(items: &mut [Value], accept: &mut dyn FnMut(Value) -> bool) {
    for i in 0..items.len() {
        items[i] = shrink(items[i].clone(), &mut |v| {
            let mut next = items.to_vec();
            next[i] = v;
            accept(Value::Array(next))
        });
    }
}

fn reduce_seq<T: Clone>(items: &mut Vec<T>, accept: &mut dyn FnMut(&[T]) -> bool) {
    let mut size = items.len();
    while size > 0 {
        let mut i = 0;
        while i + size <= items.len() {
            let mut next = items.clone();
            next.drain(i..i + size);
            if accept(&next) {
                *items = next;
            } else {
                i += 1;
            }
        }
        size /= 2;
    }
}

impl FailureArchive {
    /// Call only on a checked module after fresh verification.
    pub fn capture(module: &Module) -> Result<Option<Self>, Diagnostic> {
        let mut cases = vec![];
        for (&id, cert) in &module.certs {
            let VerificationCert::Refuted {
                failure_code,
                counterexample,
                diagnostic,
            } = cert
            else {
                continue;
            };
            if failure_code == "E_RESOURCE" {
                continue;
            }
            let node = module
                .nodes
                .get(&id)
                .ok_or_else(|| invalid("missing refuted function"))?;
            let reproduces = |args: &[Value]| {
                matches!(
                    evaluate(module, node, args),
                    Some(FnEvalOutcome::Failed(d))
                        if d.code == *failure_code
                           && d.node_id == diagnostic.node_id
                           && d.coord == diagnostic.coord
                )
            };
            if !reproduces(counterexample) {
                return Err(
                    invalid("counterexample did not reproduce at original site").node(id.to_hex())
                );
            }
            let mut minimized = counterexample.clone();
            let mut trials = 0;
            loop {
                let prev = minimized.clone();
                shrink_fields(&mut minimized, &mut |args| {
                    if trials >= MAX_TRIALS {
                        return false;
                    }
                    trials += 1;
                    reproduces(args.as_array().unwrap())
                });
                if minimized == prev || trials >= MAX_TRIALS {
                    break;
                }
            }
            cases.push(Case {
                node_id: id,
                alias: module.primary_alias(&id).map(str::to_owned),
                params: node.params.clone(),
                result: node.return_type.clone(),
                post: postcondition(module, node),
                failure_code: failure_code.clone(),
                failure_node: diagnostic.node_id.clone(),
                coord: diagnostic.coord.clone(),
                original: counterexample.clone(),
                minimized,
                trials,
            });
        }
        Ok((!cases.is_empty()).then(|| Self {
            version: 1,
            source_program_id: module.program_id(),
            cases,
        }))
    }

    /// Return success only if both witnesses now return normally. Rejecting an
    /// input via a new precondition is a domain change, not a successful replay.
    pub fn replay(&self, module: &Module) -> Result<Value, Diagnostic> {
        if self.version != 1
            || self.cases.is_empty()
            || NodeId::from_hex(&self.source_program_id).is_err()
        {
            return Err(invalid("invalid or unsupported failure archive"));
        }
        let mut success = true;
        let mut reports = vec![];
        for case in &self.cases {
            let id = match &case.alias {
                Some(name) => module.aliases.get(name),
                None => Some(&case.node_id),
            }
            .ok_or_else(|| invalid("missing target alias").alias_opt(case.alias.as_deref()))?;
            let node = module
                .nodes
                .get(id)
                .ok_or_else(|| invalid("missing target function"))?;
            if node.kind != NodeKind::Fn
                || node.params != case.params
                || node.return_type != case.result
                || postcondition(module, node) != case.post
                || node.has_holes()
                || node.effects.iter().any(|e| *e != Effect::Diverge)
            {
                return Err(invalid("incompatible target function").node(id.to_hex()));
            }
            let classify = |args: &[Value]| -> Result<Value, Diagnostic> {
                let outcome = evaluate(module, node, args)
                    .ok_or_else(|| invalid("invalid typed arguments").node(id.to_hex()))?;
                Ok(match outcome {
                    FnEvalOutcome::Returned(_) => json!({"status":"returned"}),
                    FnEvalOutcome::PreRejected => json!({"status":"pre_rejected"}),
                    FnEvalOutcome::Failed(d) => {
                        let status = if d.code == "E_RESOURCE" {
                            "inconclusive"
                        } else if d.code == case.failure_code {
                            "same_code"
                        } else {
                            "different_failure"
                        };
                        json!({"status":status,"diagnostic":d})
                    }
                })
            };
            let original = classify(&case.original)?;
            let minimized = if case.original == case.minimized {
                original.clone()
            } else {
                classify(&case.minimized)?
            };
            success &= original["status"] == "returned" && minimized["status"] == "returned";
            reports.push(json!({
                "alias": case.alias,
                "source_node_id": case.node_id,
                "target_node_id": id,
                "failure_code": case.failure_code,
                "original": original,
                "minimized": minimized,
            }));
        }
        Ok(json!({
            "success": success,
            "source_program_id": self.source_program_id,
            "program_id": module.program_id(),
            "cases": reports,
        }))
    }
}
