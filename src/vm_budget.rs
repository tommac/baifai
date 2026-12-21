//! Monotone logical allocation charges per VM. Count value slots at a fixed
//! cost, independent of platform layout or whether an Rc clone shared storage.
//! This is an execution limit, not an allocator or process RSS measurement.
use super::{RegionState, RuntimeValue as V, Vm};
use crate::diagnostic::Diagnostic;
use crate::ir::{InstOp, Operand};

pub(super) const SLOT: usize = 32;

fn exhausted(resource: &str, limit: usize) -> Diagnostic {
    Diagnostic::error("E_RESOURCE", format!("guest exceeded {limit} {resource}"))
        .detail("resource", resource)
        .detail("limit", limit)
}

fn charge(
    used: &mut usize,
    limit: Option<usize>,
    bytes: usize,
    name: &str,
) -> Result<(), Diagnostic> {
    if let Some(limit) = limit {
        *used = used
            .checked_add(bytes)
            .filter(|n| *n <= limit)
            .ok_or_else(|| exhausted(name, limit))?;
    }
    Ok(())
}

impl Vm<'_> {
    pub(super) fn charge_output(&mut self, bytes: usize) -> Result<(), Diagnostic> {
        charge(
            &mut self.output_used,
            self.config.max_output_bytes,
            bytes,
            "output_bytes",
        )
    }

    pub(super) fn charge_heap(&mut self, bytes: usize) -> Result<(), Diagnostic> {
        charge(
            &mut self.heap_used,
            self.config.max_heap_bytes,
            bytes,
            "heap_bytes",
        )
    }

    pub(super) fn reserve_op(
        &mut self,
        op: &InstOp,
        state: &RegionState<'_>,
    ) -> Result<(), Diagnostic> {
        use InstOp::*;
        let size = |a: &Operand| match state.read_ref(a) {
            Some(V::Bytes(x)) => x.len(),
            Some(V::Str(x)) => x.len(),
            Some(V::List(_, xs)) => xs.len().saturating_mul(SLOT),
            Some(V::Map(_, _, m)) => m.len().saturating_mul(2 * SLOT),
            _ => 0,
        };
        let bytes = match op {
            ConstBytes(x) => x.len(),
            ConstStr(x) => x.len(),
            StrConcat(a, b) | BytesConcat(a, b) => size(a).saturating_add(size(b)),
            StrSlice(a, ..) | BytesSlice(a, ..) | BytesToStr(a) => size(a).saturating_add(SLOT),
            StrToBytes(a) | MapKeys(a) => size(a),
            ListOf(_, xs) | Tup(xs) => xs.len().saturating_mul(SLOT),
            ListPush(xs, _) | ListSet(xs, ..) => size(xs).saturating_add(SLOT),
            MapPut(xs, ..) | MapDel(xs, ..) => size(xs).saturating_add(2 * SLOT),
            Call(_, args) => args.len().saturating_mul(2 * SLOT).saturating_add(SLOT),
            FsRead(key) | NetCall(key, _) => {
                let Some(V::Str(key)) = state.read_ref(key) else {
                    return Ok(());
                };
                let blobs = if matches!(op, FsRead(_)) {
                    &self.mocks.mocks.fs
                } else {
                    &self.mocks.mocks.net
                };
                blobs
                    .get(key.as_str())
                    .map_or_else(|| key.len().saturating_add(32), Vec::len)
                    .saturating_add(SLOT)
            }
            Inj(..) | ListGet(..) | MapGet(..) | ByteAt(..) | MapNew(..) | ListNew(..) => SLOT,
            _ => 0,
        };
        self.charge_heap(bytes)
    }

    // Do not expand arbitrarily shared trees while reporting an error or
    // tracing a limited VM. This preview bounds traversal, not host RSS.
    pub(super) fn preview(&self, value: &V) -> serde_json::Value {
        if self.config.max_heap_bytes.is_some() || self.config.max_output_bytes.is_some() {
            let mut left = 4096;
            if !fits(value, &mut left) {
                return serde_json::json!({"omitted":"large VM value"});
            }
        }
        value.to_json()
    }

    pub(super) fn emit_value(&mut self, value: &V) -> Result<(), Diagnostic> {
        if let Some(limit) = self.config.max_output_bytes {
            // Reject large or multiply shared aggregates before expanding to JSON.
            // The lower bound cannot reject a rendering which would fit.
            let mut left = limit.saturating_sub(self.output_used);
            if !fits(value, &mut left) {
                return Err(exhausted("output_bytes", limit));
            }
        }
        let text = value.display();
        self.charge_output(text.len().saturating_add(1))?;
        self.output.push_str(&text);
        self.output.push('\n');
        Ok(())
    }
}

fn fits(v: &V, left: &mut usize) -> bool {
    let n = match v {
        V::Str(s) => s.len().max(1),
        V::Bytes(b) => b.len().saturating_mul(2).max(1),
        _ => 1,
    };
    let Some(rest) = left.checked_sub(n) else {
        return false;
    };
    *left = rest;
    match v {
        V::Tuple(xs) => xs.iter().all(|x| fits(x, left)),
        V::List(_, xs) => xs.iter().all(|x| fits(x, left)),
        V::Sum { payload, .. } => fits(payload, left),
        V::Map(_, _, xs) => xs.iter().all(|(k, v)| fits(k, left) && fits(v, left)),
        _ => true,
    }
}
