use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;

/// Exact semantic coordinate inside a content-addressed BAIFAI 2.0 node.
/// Replaces human text line/column spans completely.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct Coord {
    pub region: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub block: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reg: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub op: Option<String>,
}

impl Coord {
    pub fn region(region: impl Into<String>) -> Self {
        Self {
            region: region.into(),
            block: None,
            reg: None,
            op: None,
        }
    }

    pub fn block(region: impl Into<String>, block: u32) -> Self {
        Self {
            region: region.into(),
            block: Some(block),
            reg: None,
            op: None,
        }
    }

    pub fn inst(region: impl Into<String>, block: u32, reg: u32, op: impl Into<String>) -> Self {
        Self {
            region: region.into(),
            block: Some(block),
            reg: Some(reg),
            op: Some(op.into()),
        }
    }

    pub fn term(region: impl Into<String>, block: u32, op: impl Into<String>) -> Self {
        Self {
            region: region.into(),
            block: Some(block),
            reg: None,
            op: Some(op.into()),
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct OperandWitness {
    #[serde(rename = "ref")]
    pub reference: String,
    #[serde(rename = "type")]
    pub ty: Value,
    pub value: Value,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct StackFrameWitness {
    pub node_id: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
    pub args: Vec<Value>,
    pub region: String,
    pub block: u32,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reg: Option<u32>,
}

/// Structured value witness emitted on runtime failures, assertion decompositions,
/// hole hits, and SMT/adversarial counterexample replays.
#[derive(Clone, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub struct FailureWitness {
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub entry_args: Vec<Value>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub operands: Vec<OperandWitness>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub frame_locals: BTreeMap<String, Value>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub call_stack: Vec<StackFrameWitness>,
}

#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct DiagnosticData {
    pub severity: String,
    pub code: String,
    pub message: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub node_id: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub alias: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub coord: Option<Coord>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub witness: Option<Box<FailureWitness>>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub details: BTreeMap<String, Value>,
}

/// Boxed 8-byte diagnostic handle keeping `Result<T, Diagnostic>` pointer-sized.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(transparent)]
pub struct Diagnostic(Box<DiagnosticData>);

impl std::ops::Deref for Diagnostic {
    type Target = DiagnosticData;

    fn deref(&self) -> &Self::Target {
        &self.0
    }
}

impl std::ops::DerefMut for Diagnostic {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.0
    }
}

impl Diagnostic {
    pub fn error(code: impl Into<String>, message: impl Into<String>) -> Self {
        Self(Box::new(DiagnosticData {
            severity: "error".to_owned(),
            code: code.into(),
            message: message.into(),
            node_id: None,
            alias: None,
            coord: None,
            witness: None,
            details: BTreeMap::new(),
        }))
    }

    pub fn node(mut self, node_id: impl Into<String>) -> Self {
        self.node_id = Some(node_id.into());
        self
    }

    pub fn alias_opt(mut self, alias: Option<&str>) -> Self {
        self.alias = alias.map(str::to_owned);
        self
    }

    pub fn at_coord(mut self, coord: Coord) -> Self {
        self.coord = Some(coord);
        self
    }

    pub fn with_witness(mut self, witness: FailureWitness) -> Self {
        self.witness = Some(Box::new(witness));
        self
    }

    pub fn detail(mut self, key: impl Into<String>, value: impl Into<Value>) -> Self {
        self.details.insert(key.into(), value.into());
        self
    }

    /// Produces a `<40`-token bounded AI diagnostic (`--ai-brief`), replacing oversized byte/collection
    /// witness dumps with `{_len, _sha8}` content digests while preserving failing scalar operands
    /// and attaching machine-readable `suggested_tactics` on unproven verification goals.
    pub fn compact_for_ai(&self) -> Self {
        let summarize_val = |v: &Value| -> Value {
            match v {
                Value::String(s) if s.len() > 40 => serde_json::json!({
                    "_len": s.len(),
                    "_sha8": crate::bf2p::sha256_prefix8(s.as_bytes()),
                }),
                Value::Array(xs) if xs.len() > 4 => serde_json::json!({
                    "_items": xs.len(),
                    "_sha8": crate::bf2p::sha256_prefix8(
                        serde_json::to_string(v).unwrap_or_default().as_bytes()
                    ),
                }),
                Value::Object(m) if m.len() > 4 => serde_json::json!({
                    "_keys": m.len(),
                    "_sha8": crate::bf2p::sha256_prefix8(
                        serde_json::to_string(v).unwrap_or_default().as_bytes()
                    ),
                }),
                other => other.clone(),
            }
        };

        let mut out = self.clone();
        if out.message.len() > 96 {
            out.message.truncate(93);
            out.message.push_str("...");
        }
        if let Some(w) = &mut out.witness {
            w.entry_args = w.entry_args.iter().take(4).map(summarize_val).collect();
            for op in &mut w.operands {
                op.value = summarize_val(&op.value);
            }
            w.operands.truncate(2);
            w.frame_locals.clear();
            w.call_stack.truncate(2);
            for f in &mut w.call_stack {
                f.args = f.args.iter().take(3).map(summarize_val).collect();
            }
        }
        out.details.retain(|k, _| {
            matches!(
                k.as_str(),
                "repair" | "repairs" | "suggested_tactics" | "hole_count" | "first_difference"
            )
        });
        if matches!(out.code.as_str(), "E_TOTAL_UNPROVEN" | "E_UNPROVEN")
            && !out.details.contains_key("suggested_tactics")
        {
            out.details.insert(
                "suggested_tactics".to_owned(),
                serde_json::json!(["tactic.tuple_scalarize", "strict-total"]),
            );
        }
        out
    }

    pub fn render(&self) -> String {
        let mut loc = String::new();
        if let Some(alias) = &self.alias {
            loc.push_str(alias);
        } else if let Some(id) = &self.node_id {
            loc.push_str(&id[..id.len().min(12)]);
        }
        if let Some(coord) = &self.coord {
            if !loc.is_empty() {
                loc.push('#');
            }
            loc.push_str(&coord.region);
            if let Some(b) = coord.block {
                loc.push_str(&format!("/b{b}"));
            }
            if let Some(r) = coord.reg {
                loc.push_str(&format!("/%{r}"));
            }
        }
        if loc.is_empty() {
            format!("{}[{}]: {}", self.severity, self.code, self.message)
        } else {
            format!(
                "{}: {}[{}]: {}",
                loc, self.severity, self.code, self.message
            )
        }
    }
}
