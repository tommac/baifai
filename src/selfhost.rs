//! Run a BAIFAI compiler as a pure, checked VM guest. Only the driver reads
//! files. A build returns the guest's bytes, never a host-generated substitute.
use crate::binary::encode_module;
use crate::diagnostic::Diagnostic;
use crate::ir::{Module, NodeId, NodeKind, Type};
use crate::source::expand_type_pool;
use crate::vm::{run_tests, RuntimeValue as V, Vm, VmConfig};
use crate::{CompileResult, Compiler};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::rc::Rc;

type Checked<T> = Result<T, Vec<Diagnostic>>;
const COMPILE: &str = "selfhost.compile_wire_to_bf";
const CHECK: &str = "selfhost.check_bf";
const ROUNDTRIP: &str = "selfhost.roundtrip_bf";
const TEST: &str = "selfhost.run_bf_tests";

pub fn sha256_hex(bytes: &[u8]) -> String {
    NodeId(Sha256::digest(bytes).into()).to_hex()
}

fn error(msg: impl Into<String>) -> Vec<Diagnostic> {
    vec![Diagnostic::error("E_BOOTSTRAP", msg)]
}

fn checked(result: CompileResult) -> Checked<Module> {
    if result.success() {
        Ok(result.module.unwrap())
    } else {
        Err(result.diagnostics)
    }
}

fn compare(label: &str, expected: &[u8], actual: &[u8]) -> Checked<()> {
    if expected == actual {
        return Ok(());
    }
    Err(vec![Diagnostic::error("E_BOOTSTRAP_MISMATCH", label)
        .detail("expected_sha256", sha256_hex(expected))
        .detail("actual_sha256", sha256_hex(actual))
        .detail(
            "first_difference",
            expected
                .iter()
                .zip(actual)
                .position(|(a, b)| a != b)
                .unwrap_or(expected.len().min(actual.len())),
        )])
}

fn reference(wire: &[u8]) -> Checked<Vec<u8>> {
    let module = checked(Compiler::without_cache().compile_wire(wire, "stage0"))?;
    encode_module(&module).map_err(|d| vec![d])
}

struct Guest {
    module: Module,
    config: VmConfig,
}

struct Evaluation {
    value: V,
    steps: usize,
    contract_steps: usize,
}

impl Evaluation {
    fn bytes(&self) -> Checked<&[u8]> {
        match &self.value {
            V::Bytes(v) => Ok(v),
            _ => Err(error("expected a byte sequence from the guest")),
        }
    }
}

thread_local! {
    static CACHED_GUEST_COMPILER: std::cell::RefCell<Option<([u8; 32], Module)>> =
        const { std::cell::RefCell::new(None) };
}

impl Guest {
    fn load(bytes: &[u8], max_steps: usize) -> Checked<Self> {
        let digest: [u8; 32] = Sha256::digest(bytes).into();
        let cached = CACHED_GUEST_COMPILER.with(|slot| {
            slot.borrow()
                .as_ref()
                .and_then(|(d, m)| (*d == digest).then(|| m.clone()))
        });
        let module = if let Some(m) = cached {
            m
        } else {
            let module = checked(Compiler::without_cache().compile_bytes(bytes, "compiler.bf"))?;
            if module.has_holes() || module.nodes.values().any(|n| !n.effects.is_empty()) {
                return Err(error(
                    "the compiler must be complete and declare no effects",
                ));
            }
            // The VM assumes typed operands. Check the ABI before allowing any calls.
            use Type::*;
            let reports = List(Box::new(Tuple(vec![Str, Bool, I64, I64, Str])));
            for (name, input, output) in [
                (COMPILE, vec![Bytes], Bytes),
                (CHECK, vec![Bytes], Str),
                (ROUNDTRIP, vec![Bytes], Bytes),
                (TEST, vec![Bytes, Bool, I64], reports),
            ] {
                let node = module
                    .resolve_node(name)
                    .ok_or_else(|| error(format!("missing compiler entrypoint {name}")))?;
                if node.kind != NodeKind::Fn
                    || node.params != input
                    || node.return_type != Sum(vec![Str, output])
                {
                    return Err(error(format!("incorrect compiler signature for {name}")));
                }
            }
            CACHED_GUEST_COMPILER.with(|slot| {
                *slot.borrow_mut() = Some((digest, module.clone()));
            });
            module
        };
        Ok(Self {
            module,
            config: VmConfig {
                max_steps,
                ..VmConfig::pure_default()
            },
        })
    }

    fn call(&self, name: &str, args: Vec<V>) -> Checked<Evaluation> {
        let mut vm = Vm::new(&self.module, self.config.clone(), None);
        let f = &self.module.nodes[&self.module.aliases[name]];
        let result = vm
            .eval_function(f, args)
            .map_err(|d| vec![d.detail("entrypoint", name)])?;
        let value = match result {
            V::Sum {
                tag: 1, payload, ..
            } => Rc::unwrap_or_clone(payload),
            V::Sum {
                tag: 0, payload, ..
            } => {
                let message = payload.display();
                let code = message
                    .split(':')
                    .next()
                    .filter(|s| {
                        s.starts_with("E_")
                            && s.bytes()
                                .all(|b| b.is_ascii_uppercase() || b == b'_' || b.is_ascii_digit())
                    })
                    .unwrap_or("E_SELFHOST");
                return Err(vec![
                    Diagnostic::error(code, message.clone()).detail("entrypoint", name)
                ]);
            }
            _ => return Err(error(format!("invalid return from {name}"))),
        };
        Ok(Evaluation {
            value,
            steps: vm.steps(),
            contract_steps: vm.contract_steps(),
        })
    }

    fn compile(&self, wire: &[u8]) -> Checked<Evaluation> {
        self.call(COMPILE, vec![V::bytes(wire.to_vec())])
    }

    fn replay_tests(&self, name: &str, bytes: &[u8], allow_io: bool) -> Checked<Vec<Value>> {
        let module = checked(Compiler::without_cache().compile_bytes(bytes, name))?;
        let mut cfg = VmConfig::pure_default().with_io(allow_io);
        cfg.max_steps = 50_000;
        let expected = run_tests(&module, &cfg);
        let tests = self.call(
            TEST,
            vec![
                V::bytes(bytes.to_vec()),
                V::Bool(allow_io),
                V::I64(cfg.max_steps as i64),
            ],
        )?;
        let V::List(_, items) = tests.value else {
            return Err(error("invalid guest test list"));
        };
        if expected.is_empty() || items.len() != expected.len() {
            return Err(error(format!("missing or extra guest tests in {name}")));
        }
        let mut reports = Vec::new();
        for (item, test) in items.iter().zip(expected) {
            let want = V::tuple(vec![
                V::str(test.name.clone()),
                V::Bool(true),
                V::I64(test.steps as i64),
                V::I64(test.contract_steps as i64),
                V::str(test.output.clone()),
            ]);
            if !test.passed() || *item != want {
                return Err(vec![Diagnostic::error(
                    "E_BOOTSTRAP_MISMATCH",
                    format!("guest test mismatch in {name}"),
                )
                .detail("guest", item.to_json())
                .detail("host", json!(test))]);
            }
            reports.push(json!({"module":name,"test":test.name,"passed":true,"guest_steps":test.steps,"guest_contract_steps":test.contract_steps,"output":test.output}));
        }
        Ok(reports)
    }
}

pub struct Build {
    pub bytes: Vec<u8>,
    pub report: Value,
    pub program_id: String,
    pub nodes: usize,
    /// The generic functions of the source that nothing calls. No module holds them.
    pub uncalled: Vec<String>,
    /// Its functions that stand for one of the same name from a `!use ... *`.
    pub replaced: Vec<String>,
    /// Successful guest assembly passes for the requested source, excluding
    /// contract execution, validation tests and the separate golden corpus.
    pub compile_steps: u64,
}

/// Compile independently with the supplied BAIFAI binary. Static checking of
/// the result is mandatory. The optional host comparison is a second compiler.
pub fn self_build(
    compiler: &[u8],
    wire: &[u8],
    max_steps: usize,
    allow_partial: bool,
    cross_check: bool,
) -> Checked<Build> {
    if !crate::wire::is_json_wire_input(wire) {
        let module = checked(Compiler::without_cache().compile_wire(wire, "compact"))?;
        let mut build = compile_lowered(compiler, &module, max_steps, allow_partial)?;
        build.report["source_sha256"] = json!(sha256_hex(wire));
        build.report["frontend"] = json!("compact");
        return Ok(build);
    }
    let guest = Guest::load(compiler, max_steps)?;
    let result = guest.compile(wire)?;
    let bytes = result.bytes()?;
    let module = checked(Compiler::without_cache().compile_bytes(bytes, "guest output"))?;
    if module.has_holes() && !allow_partial {
        return Err(vec![Diagnostic::error(
            "E_PARTIAL_MODULE",
            "guest output contains typed holes",
        )]);
    }
    if cross_check {
        compare("host and guest builds differ", &reference(wire)?, bytes)?;
    }
    let program_id = module.program_id();
    let report = json!({
        "success":true,"compiler_sha256":sha256_hex(compiler),"wire_sha256":sha256_hex(wire),
        "program_id":program_id,"sha256":sha256_hex(bytes),"bf_bytes":bytes.len(),
        "nodes":module.nodes.len(),"partial":module.has_holes(),"cross_checked":cross_check,
        "compile_steps":result.steps,"contract_steps":result.contract_steps
    });
    Ok(Build {
        bytes: bytes.to_vec(),
        report,
        program_id,
        nodes: module.nodes.len(),
        uncalled: Vec::new(),
        replaced: Vec::new(),
        compile_steps: result.steps as u64,
    })
}

/// Run the guest after compact, gene or patch expansion. Require equality
/// against the original lowering, including aliases and the module name.
/// Only the verifier can attach certificates to the returned executable.
pub fn compile_lowered(
    compiler: &[u8],
    module: &Module,
    max_steps: usize,
    allow_partial: bool,
) -> Checked<Build> {
    let source = crate::source::module_to_source(module)?;
    let wire = serde_json::to_vec(&source).map_err(|e| error(e.to_string()))?;
    let mut build = self_build(compiler, &wire, max_steps, allow_partial, false)?;
    let mut reference = module.clone();
    reference.certs.clear();
    reference.total_proven = false;
    compare(
        "guest changed the lowered module",
        &encode_module(&reference).map_err(|d| vec![d])?,
        &build.bytes,
    )?;
    build.report["cross_checked"] = json!(true);
    build.uncalled.clone_from(&module.uncalled);
    build.replaced.clone_from(&module.replaced);
    Ok(build)
}

/// Resolve the same compiler for interactive and batch builds. An explicit
/// pin takes precedence, even when the file is missing or incompatible. Links
/// are followed first, so a link to an unpacked download finds its compiler.
pub fn configured_compiler() -> Checked<Vec<u8>> {
    use std::path::PathBuf;
    let path = std::env::var_os("BAIFAI_COMPILER")
        .map(PathBuf::from)
        .or_else(|| {
            std::env::current_exe()
                .ok()?
                .canonicalize()
                .ok()?
                .parent()?
                .parent()
                .map(|p| p.join("baifai/compiler.bf"))
        })
        .unwrap_or_else(|| PathBuf::from("target/baifai/compiler.bf"));
    std::fs::read(&path).map_err(|e| {
        let message = format!("the compiler {}: {e}", path.display());
        vec![Diagnostic::error("E_IO", message)
            .detail("compiler", path.display().to_string())
            .detail(
                "hint",
                "keep the downloaded folder together, run make or set BAIFAI_COMPILER",
            )]
    })
}

/// Only transfer proof metadata after comparing the entire executable body, and what only the source
/// tells.
pub fn compile_artifact(compiler: &[u8], module: &Module) -> Checked<(Module, Build)> {
    let build = compile_lowered(compiler, module, 500_000_000, module.has_holes())?;
    let mut compiled = crate::binary::decode_module(&build.bytes).map_err(|d| vec![d])?;
    compiled.certs.clone_from(&module.certs);
    compiled.total_proven = module.total_proven;
    compiled.proofs_checked = module.proofs_checked;
    compiled.uncalled.clone_from(&module.uncalled);
    compiled.replaced.clone_from(&module.replaced);
    Ok((compiled, build))
}

pub const CORPUS: [&str; 4] = ["core", "io", "holes", "raytracer"];

/// Stage 0 assembles the source. An optional previous compiler can independently
/// produce Stage 1 using the pre-pool wire vocabulary. Both later passes consume
/// exactly the original, unexpanded source. No stage gets to skip the corpus.
pub fn bootstrap(
    wire: &[u8],
    pin: Option<&[u8]>,
    seed: Option<&[u8]>,
    max_steps: usize,
    mut corpus: impl FnMut(&str) -> Checked<(Vec<u8>, Vec<u8>)>,
) -> Checked<Build> {
    let host = reference(wire)?;
    if let Some(pin) = pin {
        compare("pinned Stage 1 differs from source", &host, pin)?;
    }
    let mut seed_report = Value::Null;
    let mut compile_steps = 0u64;
    let first = if let Some(seed) = seed {
        let mut doc = serde_json::from_slice(wire)
            .map_err(|e| error(format!("invalid compiler source: {e}")))?;
        expand_type_pool(&mut doc).map_err(|d| vec![d])?;
        let expanded = serde_json::to_vec(&doc).expect("wire JSON");
        let output = Guest::load(seed, max_steps)?.compile(&expanded)?;
        compile_steps = output.steps as u64;
        compare(
            "previous compiler disagrees with Stage 0",
            &host,
            output.bytes()?,
        )?;
        seed_report = json!({"sha256":sha256_hex(seed),"expanded_wire_bytes":expanded.len(),"compile_steps":output.steps,"bit_exact":true});
        output.bytes()?.to_vec()
    } else {
        host
    };
    let stage1 = Guest::load(&first, max_steps)?;
    let second = stage1.compile(wire)?;
    let bytes = second.bytes()?;
    compare("Stage 1 and Stage 2 differ", &first, bytes)?;
    let stage2 = Guest::load(bytes, max_steps)?;
    let third = stage2.compile(wire)?;
    compare("Stage 2 and Stage 3 differ", bytes, third.bytes()?)?;
    compile_steps = compile_steps
        .saturating_add(second.steps as u64)
        .saturating_add(third.steps as u64);

    let compiler_tests = run_tests(&stage2.module, &stage2.config);
    if compiler_tests.is_empty() || compiler_tests.iter().any(|test| !test.passed()) {
        return Err(vec![Diagnostic::error(
            "E_BOOTSTRAP",
            "the compiler must pass its internal tests",
        )
        .detail("tests", json!(compiler_tests))]);
    }
    let pid = stage2.module.program_id();
    let check = stage2.call(CHECK, vec![second.value.clone()])?;
    if check.value != V::str(pid.clone()) {
        return Err(error("Stage 2 self-check returned the wrong program ID"));
    }
    let roundtrip = stage2.call(ROUNDTRIP, vec![second.value.clone()])?;
    compare("Stage 2 failed self-roundtrip", bytes, roundtrip.bytes()?)?;

    let mut corpus_verified = Vec::new();
    let mut tests = Vec::new();
    for name in CORPUS {
        let (source, golden) = corpus(name)?;
        let built = stage2.compile(&source)?;
        compare(
            &format!("Stage 2 built a different {name}"),
            &golden,
            built.bytes()?,
        )?;
        corpus_verified.push(json!({"example":name,"bf_bytes":golden.len(),"sha256":sha256_hex(&golden),"compile_steps":built.steps,"bit_exact":true}));
        if matches!(name, "core" | "io") {
            tests.extend(stage2.replay_tests(name, built.bytes()?, name == "io")?);
        }
    }
    let report = json!({
        "success":true,"fixed_point_verified":true,"program_id":pid,"compile_steps":compile_steps,
        "node_count":stage2.module.nodes.len(),"alias_count":stage2.module.aliases.len(),
        "diverge_node_count":0,"hole_count":0,"wire_bytes":wire.len(),"wire_sha256":sha256_hex(wire),
        "seed":seed_report,"stage1_pin_verified":pin.is_some(),"stage0_source_verified":true,
        "stage1_bf_bytes":first.len(),"stage2_bf_bytes":bytes.len(),"stage3_bf_bytes":third.bytes()?.len(),
        "stage1_sha256":sha256_hex(&first),"stage2_sha256":sha256_hex(bytes),"stage3_sha256":sha256_hex(third.bytes()?),
        "stage1_to_stage2_steps":second.steps,"stage1_to_stage2_contract_steps":second.contract_steps,
        "stage2_to_stage3_steps":third.steps,"stage2_to_stage3_contract_steps":third.contract_steps,
        "stage2_self_check_steps":check.steps,"stage2_self_roundtrip_verified":true,
        "compiler_tests":compiler_tests,"corpus_bit_exact":corpus_verified,"meta_vm_tests":tests
    });
    Ok(Build {
        bytes: bytes.to_vec(),
        report,
        program_id: pid,
        nodes: stage2.module.nodes.len(),
        uncalled: Vec::new(),
        replaced: Vec::new(),
        compile_steps,
    })
}
