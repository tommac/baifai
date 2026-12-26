//! Native BAIFAI 2.1 application builder (`baifai app-build`) and local server (`baifai app-serve`).
//!
//! Compiles a `.bfp` module graph, proves it total through the self-hosted guest compiler and
//! emits an HTML page plus C11/PS5/Go/WGSL artifacts. An application supplies its own page with
//! `--page-host`. The server hosts that page and relays WebSocket frames between peers.

use baifai::bf2p::{extract_use_directives, needs_bf2p, Beside};
use baifai::binary::{atomic_write_bytes, decode_module, encode_module, write_files};
use baifai::bindgen::{
    check_no_effects, emit_c11_aot_compiler, generate_bindings_with_page, has_an_effect, GENERATOR,
};
use baifai::compiler::{name_unread, Compiler};
use baifai::diagnostic::Diagnostic;
use baifai::ir::{Module, NodeId, NodeKind, VerificationCert};
use baifai::selfhost::sha256_hex;
use baifai::verify::{verify_total_proof_gate_with_trusted_certs, VerifyOptions};
use baifai::vm::{run_tests, VmConfig};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, RwLock};

// ============================================================================
// 1. Topological 100%-BAIFAI `.bfp` Graph Builder (`baifai app-build`)
// ============================================================================

/// The source of the module that `user` names as `used`, if it lies beside `user`: then `app-build` builds the module
/// itself. Any other module, and one that `--link` names, has to be compiled already, as for `build-total`.
fn source_of(user: &Path, used: &str, linked: &BTreeSet<String>) -> Option<PathBuf> {
    let source = user.with_file_name(used).with_extension("bfp");
    let named_alone = used.ends_with(".bf") && !used.contains('/');
    (named_alone && !linked.contains(used) && source.exists()).then_some(source)
}

fn collect_topo_bfp(
    bfp_path: &Path,
    linked: &BTreeSet<String>,
    visited: &mut BTreeSet<PathBuf>,
    order: &mut Vec<PathBuf>,
) -> Result<(), Vec<Diagnostic>> {
    let canon = bfp_path.canonicalize().map_err(|e| {
        vec![Diagnostic::error(
            "E_IO",
            format!("{}: {e}", bfp_path.display()),
        )]
    })?;
    if !visited.insert(canon.clone()) {
        return Ok(());
    }
    let src = std::fs::read_to_string(&canon)
        .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
    if needs_bf2p(&src) {
        let uses = extract_use_directives(&src).map_err(|d| vec![d])?;
        for u in uses {
            if let Some(source) = source_of(&canon, &u.path, linked) {
                collect_topo_bfp(&source, linked, visited, order)?;
            }
        }
    }
    order.push(canon);
    Ok(())
}

/// A link can be for any source of the app, but it has to be for one of them.
fn check_app_links(
    topo: &[PathBuf],
    links: &[PathBuf],
    linked: &BTreeSet<String>,
    modules: &BTreeMap<String, Module>,
) -> Result<(), Vec<Diagnostic>> {
    let mut taken = BTreeSet::new();
    let mut is_json = false;
    for file in topo {
        let source = std::fs::read(file).map_err(|e| {
            let path = file.display();
            vec![Diagnostic::error("E_IO", format!("{path}: {e}"))]
        })?;
        let is_built = |name: &String| source_of(file, name, linked).is_some();
        let used = crate::used_names(&source).unwrap_or_default();
        let built = used.into_iter().filter(is_built).collect();
        let (imports, beside) = crate::read_imports(file, &source, links, None, &built)?;
        let Some(programs) = crate::used_programs(&source, &imports, &beside) else {
            return Ok(());
        };
        taken.extend(programs);
        is_json = crate::is_json_wire_input(&source);
    }
    crate::check_links(links, &taken, modules, is_json)
}

/// Raise this whenever a front end or the strict gate starts refusing programs it used to accept.
/// A cached module keeps its verdict, so an old cache would keep a withdrawn proof.
const APP_BUILD_CACHE_VERSION: u32 = 5;
static AOT_TEMP_NONCE: AtomicU64 = AtomicU64::new(1);

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct CachedAppModule {
    source_sha256: String,
    dep_digests: BTreeMap<String, String>,
    bf_sha256: String,
    program_id: String,
    tests_passed: usize,
    #[serde(default)]
    uncalled: Vec<String>,
    #[serde(default)]
    replaced: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct AppBuildCache {
    version: u32,
    compiler_sha256: String,
    modules: BTreeMap<String, CachedAppModule>,
    #[serde(default)]
    root_program_id: String,
    #[serde(default)]
    bindgen_sha256: BTreeMap<String, String>,
    /// Digest of the `--page-host` file, or empty for the built-in page.
    #[serde(default)]
    page_host_sha256: String,
}

fn ensure_aot_guest_compiler(
    guest_bytes: &[u8],
    compiler_sha256: &str,
) -> Result<Option<PathBuf>, Vec<Diagnostic>> {
    let aot_dir = std::env::var_os("BAIFAI_AOT_CACHE_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("target/baifai/.aot"));
    if std::fs::create_dir_all(&aot_dir).is_err() {
        return Ok(None);
    }
    let bin_path = aot_dir.join(format!("compiler-v2-{compiler_sha256}"));
    if bin_path.exists() {
        if let Ok(out) = Command::new(&bin_path).arg("--compiler-sha256").output() {
            if out.status.success()
                && String::from_utf8_lossy(&out.stdout).trim() == compiler_sha256
            {
                return Ok(Some(bin_path));
            }
        }
        let _ = std::fs::remove_file(&bin_path);
    }

    let checked = Compiler::without_cache().compile_bytes(guest_bytes, "compiler.bf");
    if !checked.success() {
        return Err(checked.diagnostics);
    }
    let compiler_mod = checked.module.unwrap();
    let c_src = emit_c11_aot_compiler(&compiler_mod, compiler_sha256).map_err(|d| vec![d])?;

    let pid = std::process::id();
    let nonce = AOT_TEMP_NONCE.fetch_add(1, Ordering::Relaxed);
    let tmp_c = aot_dir.join(format!("compiler-{compiler_sha256}.{pid}.{nonce}.c"));
    let tmp_bin = aot_dir.join(format!("compiler-{compiler_sha256}.{pid}.{nonce}.bin"));
    if std::fs::write(&tmp_c, c_src.as_bytes()).is_err() {
        return Ok(None);
    }

    let cc = std::env::var("CC").unwrap_or_else(|_| "cc".to_owned());
    let status = Command::new(&cc)
        .args(["-std=c11", "-O1", "-w"])
        .arg(&tmp_c)
        .arg("-o")
        .arg(&tmp_bin)
        .status();
    let _ = std::fs::remove_file(&tmp_c);

    match status {
        Ok(s) if s.success() => {
            if std::fs::rename(&tmp_bin, &bin_path).is_err() {
                let _ = std::fs::remove_file(&tmp_bin);
                if bin_path.exists() {
                    return Ok(Some(bin_path));
                }
                return Ok(None);
            }
            Ok(Some(bin_path))
        }
        _ => {
            let _ = std::fs::remove_file(&tmp_bin);
            Ok(None)
        }
    }
}

/// Compiles `module` through the self-hosted BAIFAI guest compiler (`compiler.bf`) using the
/// SHA-256-verified native AOT binary when a C11 host compiler is present (or pure interpreted
/// VM fallback otherwise), and enforces byte-for-byte identity against the lowered module.
pub fn compile_artifact_aot_verified(
    guest_bytes: &[u8],
    compiler_sha256: &str,
    module: &Module,
) -> Result<(Module, Value), Vec<Diagnostic>> {
    let Some(aot_bin) = ensure_aot_guest_compiler(guest_bytes, compiler_sha256)? else {
        let (compiled, build) = baifai::selfhost::compile_artifact(guest_bytes, module)?;
        return Ok((compiled, build.report));
    };

    let source = baifai::source::module_to_source(module)?;
    let wire = serde_json::to_vec(&source)
        .map_err(|e| vec![Diagnostic::error("E_BOOTSTRAP", e.to_string())])?;

    let scratch_dir = aot_bin.parent().unwrap_or(Path::new("."));
    let pid = std::process::id();
    let nonce = AOT_TEMP_NONCE.fetch_add(1, Ordering::Relaxed);
    let tmp_wire = scratch_dir.join(format!(".aot-wire-{pid}-{nonce}.json"));
    let tmp_bf = scratch_dir.join(format!(".aot-out-{pid}-{nonce}.bf"));
    std::fs::write(&tmp_wire, &wire).map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;

    let output = Command::new(&aot_bin).arg(&tmp_wire).arg(&tmp_bf).output();
    let _ = std::fs::remove_file(&tmp_wire);

    let output = match output {
        Ok(o) => o,
        Err(e) => {
            let _ = std::fs::remove_file(&tmp_bf);
            return Err(vec![Diagnostic::error("E_BOOTSTRAP", e.to_string())]);
        }
    };

    if !output.status.success() {
        let _ = std::fs::remove_file(&tmp_bf);
        let msg = String::from_utf8_lossy(&output.stderr).trim().to_owned();
        let code = msg
            .split(':')
            .next()
            .filter(|s| {
                s.starts_with("E_")
                    && s.bytes()
                        .all(|b| b.is_ascii_uppercase() || b == b'_' || b.is_ascii_digit())
            })
            .unwrap_or("E_SELFHOST")
            .to_owned();
        return Err(vec![Diagnostic::error(
            code,
            if msg.is_empty() {
                "native AOT guest compiler exited with failure".to_owned()
            } else {
                msg
            },
        )
        .detail("entrypoint", "selfhost.compile_wire_to_bf")]);
    }

    let guest_out_bytes = std::fs::read(&tmp_bf).map_err(|e| {
        let _ = std::fs::remove_file(&tmp_bf);
        vec![Diagnostic::error("E_IO", e.to_string())]
    })?;
    let _ = std::fs::remove_file(&tmp_bf);

    let checked_out = Compiler::without_cache().compile_bytes(&guest_out_bytes, "aot guest output");
    if !checked_out.success() {
        return Err(checked_out.diagnostics);
    }

    let mut reference = module.clone();
    reference.certs.clear();
    reference.total_proven = false;
    let expected_bytes = encode_module(&reference).map_err(|d| vec![d])?;
    if expected_bytes != guest_out_bytes {
        return Err(vec![Diagnostic::error(
            "E_BOOTSTRAP_MISMATCH",
            "guest changed the lowered module",
        )
        .detail("expected_sha256", sha256_hex(&expected_bytes))
        .detail("actual_sha256", sha256_hex(&guest_out_bytes))]);
    }

    let mut compiled = decode_module(&guest_out_bytes).map_err(|d| vec![d])?;
    compiled.certs.clone_from(&module.certs);
    compiled.total_proven = module.total_proven;
    compiled.proofs_checked = module.proofs_checked;
    compiled.uncalled.clone_from(&module.uncalled);
    compiled.replaced.clone_from(&module.replaced);

    let report = json!({
        "success": true,
        "engine": "aot_c11_guest",
        "compiler_sha256": compiler_sha256,
        "wire_sha256": sha256_hex(&wire),
        "program_id": compiled.program_id(),
        "sha256": sha256_hex(&guest_out_bytes),
        "bf_bytes": guest_out_bytes.len(),
        "nodes": compiled.nodes.len(),
        "cross_checked": true,
    });
    Ok((compiled, report))
}

/// Builds the app and stores its files. A refusal leaves everything in `out_dir` as it was.
pub fn build_baifai_app(
    entry_bfp: &Path,
    out_dir: &Path,
    links: &[PathBuf],
    _fast: bool,
    page_host: Option<&Path>,
) -> Result<Value, Vec<Diagnostic>> {
    let page = page_host
        .map(std::fs::read_to_string)
        .transpose()
        .map_err(|e| {
            let path = page_host.unwrap_or_else(|| Path::new("")).display();
            vec![Diagnostic::error("E_IO", format!("{path}: {e}"))]
        })?;
    let none = BTreeSet::new();
    let (modules, _) = crate::read_imports(entry_bfp, b"", links, None, &none)?;
    let linked: BTreeSet<String> = modules.keys().cloned().collect();
    let mut visited = BTreeSet::new();
    let mut topo = Vec::new();
    collect_topo_bfp(entry_bfp, &linked, &mut visited, &mut topo)?;
    if !links.is_empty() {
        check_app_links(&topo, links, &linked, &modules)?;
    }

    let guest_bytes = baifai::selfhost::configured_compiler()?;
    let compiler_sha256 = sha256_hex(&guest_bytes);
    let cache_file = out_dir.join(".baifai-app-cache.json");
    let prev_cache: Option<AppBuildCache> = std::fs::read(&cache_file)
        .ok()
        .and_then(|raw| serde_json::from_slice::<AppBuildCache>(&raw).ok())
        .filter(|c| c.version == APP_BUILD_CACHE_VERSION && c.compiler_sha256 == compiler_sha256);

    let mut next_cache = AppBuildCache {
        version: APP_BUILD_CACHE_VERSION,
        compiler_sha256: compiler_sha256.clone(),
        modules: BTreeMap::new(),
        root_program_id: String::new(),
        bindgen_sha256: BTreeMap::new(),
        // What is generated depends on the generator too, which a newer command brings with it.
        page_host_sha256: sha256_hex(
            &[GENERATOR, page.as_deref().unwrap_or_default().as_bytes()].concat(),
        ),
    };

    let mut built_modules: BTreeMap<String, Module> = BTreeMap::new();
    let mut schemas = BTreeMap::new();
    let mut source_digests: BTreeMap<String, String> = BTreeMap::new();
    let mut trusted_proven_certs: BTreeMap<NodeId, VerificationCert> = BTreeMap::new();
    // Functions whose proof comes from the module file of an earlier build.
    let mut claimed: BTreeSet<NodeId> = BTreeSet::new();
    let mut module_reports = Vec::new();
    let mut last_module: Option<Module> = None;
    let mut last_bf_path = PathBuf::new();
    let mut to_store: Vec<(PathBuf, Vec<u8>)> = Vec::new();

    for bfp in &topo {
        let stem = bfp
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("module")
            .to_owned();
        let bf_name = format!("{stem}.bf");
        let dst_bf = out_dir.join(&bf_name);
        let src_text = std::fs::read_to_string(bfp)
            .map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
        let src_sha = sha256_hex(src_text.as_bytes());

        let mut used = BTreeSet::new();
        if needs_bf2p(&src_text) {
            let uses = extract_use_directives(&src_text).unwrap_or_default();
            used.extend(uses.into_iter().map(|u| u.path));
        }
        let built_here = |name: &String| source_of(bfp, name, &linked).is_some();
        let (built, compiled): (BTreeSet<_>, BTreeSet<_>) = used.into_iter().partition(built_here);
        let (mut imports, beside) =
            crate::read_imports(bfp, src_text.as_bytes(), links, None, &built)?;
        let mut dep_digests = BTreeMap::new();
        for name in built {
            // There is none yet if the two sources use each other.
            if let Some(module) = built_modules.get(&name) {
                let digest = format!("{}:{}", module.program_id(), source_digests[&name]);
                imports.insert(name.clone(), module.clone());
                dep_digests.insert(name, digest);
            }
        }
        for name in compiled {
            if let Some(module) = imports.get(&name) {
                let source = beside.get(&name).map(|s| sha256_hex(s.text.as_bytes()));
                let digest = format!("{}:{}", module.program_id(), source.unwrap_or_default());
                dep_digests.insert(name, digest);
            }
        }

        let cached_hit = prev_cache
            .as_ref()
            .and_then(|c| c.modules.get(&bf_name))
            .filter(|entry| entry.source_sha256 == src_sha && entry.dep_digests == dep_digests)
            .and_then(|entry| {
                let raw = std::fs::read(&dst_bf).ok()?;
                let bf_sha = sha256_hex(&raw);
                if bf_sha != entry.bf_sha256 {
                    return None;
                }
                let mut decoded = decode_module(&raw).ok()?;
                if !decoded.total_proven || decoded.program_id() != entry.program_id {
                    return None;
                }
                decoded.uncalled.clone_from(&entry.uncalled);
                decoded.replaced.clone_from(&entry.replaced);
                Some((decoded, bf_sha, entry.tests_passed))
            });

        let (module, bf_sha256, tests_passed, cache_reused) =
            if let Some((decoded, bf_sha, t_passed)) = cached_hit {
                (decoded, bf_sha, t_passed, true)
            } else {
                let source = src_text.as_bytes();
                schemas.extend(crate::names_of_imports(
                    source,
                    &imports,
                    beside,
                    links,
                    &[],
                ));
                let (res, _) = Compiler::without_cache().compile_wire_with_imports_and_schemas(
                    source,
                    &bfp.to_string_lossy(),
                    &[],
                    &imports,
                    &schemas,
                );
                if !res.success() {
                    return Err(res.diagnostics);
                }
                let mut m = res.module.unwrap();
                // What is generated for the last one, the app, can have no effect, not even in a test.
                if Some(bfp) == topo.last() && m.nodes.values().any(|n| !n.effects.is_empty()) {
                    check_no_effects(&m).map_err(|d| vec![d])?;
                }
                let gate = verify_total_proof_gate_with_trusted_certs(
                    &mut m,
                    &VerifyOptions::strict_total(),
                    &trusted_proven_certs,
                );
                if !gate.passed {
                    return Err(gate.diagnostics);
                }
                m.proofs_checked = !m.certs.keys().any(|id| claimed.contains(id));
                let (guest_m, _) =
                    compile_artifact_aot_verified(&guest_bytes, &compiler_sha256, &m)?;
                let bf_bytes = encode_module(&guest_m).map_err(|d| vec![d])?;
                let bf_sha = sha256_hex(&bf_bytes);
                to_store.push((dst_bf.clone(), bf_bytes));

                let has_impure_tests = guest_m
                    .nodes
                    .values()
                    .any(|n| n.kind == NodeKind::Test && !n.effects.is_empty());
                let t_passed = if has_impure_tests {
                    let mut cfg = VmConfig::pure_default();
                    cfg.max_steps = 10_000_000;
                    let tests = run_tests(&guest_m, &cfg);
                    for tr in &tests {
                        if !tr.passed() {
                            // Nobody can give this command a permission.
                            if (tr.diagnostic.as_ref()).is_some_and(|d| d.code == "E_CAPABILITY") {
                                return Err(vec![has_an_effect(&tr.name)]);
                            }
                            return Err(vec![tr.diagnostic.clone().unwrap_or_else(|| {
                                Diagnostic::error(
                                    "E_TEST_ASSERT",
                                    format!("test '{}' failed", tr.name),
                                )
                            })]);
                        }
                    }
                    tests.len()
                } else {
                    gate.passed_compile_time_tests
                };
                (guest_m, bf_sha, t_passed, false)
            };

        if module.total_proven {
            for (nid, cert) in &module.certs {
                if matches!(cert, VerificationCert::Proven { .. }) {
                    trusted_proven_certs.insert(*nid, cert.clone());
                    if !module.proofs_checked {
                        claimed.insert(*nid);
                    }
                }
            }
        }

        let pid = module.program_id();
        next_cache.modules.insert(
            bf_name.clone(),
            CachedAppModule {
                source_sha256: src_sha.clone(),
                dep_digests,
                bf_sha256,
                program_id: pid.clone(),
                tests_passed,
                uncalled: module.uncalled.clone(),
                replaced: module.replaced.clone(),
            },
        );

        module_reports.push(json!({
            "module": bf_name,
            "program_id": pid,
            "nodes": module.nodes.len(),
            "total_proven": module.is_total_proven(),
            "total_claimed": module.is_total_claimed(),
            "tests_passed": tests_passed,
            "cached": cache_reused,
        }));
        name_unread(module_reports.last_mut().expect("one"), &module);
        source_digests.insert(bf_name.clone(), src_sha);
        schemas.insert(bf_name.clone(), Beside::source(src_text, &imports));
        built_modules.insert(bf_name, module.clone());
        last_module = Some(module);
        last_bf_path = dst_bf;
    }

    let root_mod = last_module.ok_or_else(|| {
        vec![Diagnostic::error(
            "E_APP_BUILD",
            "no BAIFAI modules discovered",
        )]
    })?;
    let root_pid = root_mod.program_id();
    next_cache.root_program_id.clone_from(&root_pid);

    let gen_dir = out_dir.join("gen");
    let mut html_out = out_dir.join("App4K.html");
    let mut emitted_files = Vec::new();
    let bindgen_cached = prev_cache
        .as_ref()
        .filter(|c| {
            c.root_program_id == root_pid
                && c.page_host_sha256 == next_cache.page_host_sha256
                && !c.bindgen_sha256.is_empty()
        })
        .and_then(|c| {
            let mut paths = Vec::with_capacity(c.bindgen_sha256.len());
            for (fname, expected_sha) in &c.bindgen_sha256 {
                let dest = if fname.ends_with(".html") {
                    out_dir.join(fname)
                } else {
                    gen_dir.join(fname)
                };
                let raw = std::fs::read(&dest).ok()?;
                if sha256_hex(&raw) != *expected_sha {
                    return None;
                }
                if fname.ends_with(".html") {
                    html_out = dest.clone();
                }
                paths.push(dest);
            }
            Some((paths, c.bindgen_sha256.clone()))
        });

    if let Some((paths, shas)) = bindgen_cached {
        emitted_files = paths;
        next_cache.bindgen_sha256 = shas;
    } else {
        let targets = vec![
            "js".to_owned(),
            "c11".to_owned(),
            "go".to_owned(),
            "wgsl".to_owned(),
            "app4k".to_owned(),
        ];
        let generated = generate_bindings_with_page(&root_mod, &targets, page.as_deref())
            .map_err(|d| vec![d])?;
        for (fname, content) in &generated {
            let dest = if fname.ends_with(".html") {
                html_out = out_dir.join(fname);
                html_out.clone()
            } else {
                gen_dir.join(fname)
            };
            next_cache
                .bindgen_sha256
                .insert(fname.clone(), sha256_hex(content.as_bytes()));
            emitted_files.push(dest.clone());
            to_store.push((dest, content.clone().into_bytes()));
        }
    }

    crate::forget_old_files();
    write_files(&to_store).map_err(|d| vec![d])?;
    if let Ok(cache_bytes) = serde_json::to_vec_pretty(&next_cache) {
        let _ = atomic_write_bytes(&cache_file, &cache_bytes);
    }

    Ok(json!({
        "success": true,
        "program_id": root_pid,
        "root_bf": last_bf_path,
        "app_4k_html": html_out,
        "modules": module_reports,
        "emitted_files": emitted_files,
    }))
}

// ============================================================================
// 2. Pure-Rust RFC 6455 WebSocket + SHA-1 / Base64 (Zero External Crates)
// ============================================================================

fn sha1_digest(data: &[u8]) -> [u8; 20] {
    let mut h0: u32 = 0x6745_2301;
    let mut h1: u32 = 0xEFCD_AB89;
    let mut h2: u32 = 0x98BA_DCFE;
    let mut h3: u32 = 0x1032_5476;
    let mut h4: u32 = 0xC3D2_E1F0;

    let bit_len = (data.len() as u64) * 8;
    let mut msg = data.to_vec();
    msg.push(0x80);
    while (msg.len() % 64) != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bit_len.to_be_bytes());

    for chunk in msg.chunks(64) {
        let mut w = [0u32; 80];
        for i in 0..16 {
            w[i] = u32::from_be_bytes([
                chunk[i * 4],
                chunk[i * 4 + 1],
                chunk[i * 4 + 2],
                chunk[i * 4 + 3],
            ]);
        }
        for i in 16..80 {
            w[i] = (w[i - 3] ^ w[i - 8] ^ w[i - 14] ^ w[i - 16]).rotate_left(1);
        }
        let (mut a, mut b, mut c, mut d, mut e) = (h0, h1, h2, h3, h4);
        for (i, &wi) in w.iter().enumerate() {
            let (f, k) = match i {
                0..=19 => ((b & c) | ((!b) & d), 0x5A82_7999),
                20..=39 => (b ^ c ^ d, 0x6ED9_EBA1),
                40..=59 => ((b & c) | (b & d) | (c & d), 0x8F1B_BCDC),
                _ => (b ^ c ^ d, 0xCA62_C1D6),
            };
            let temp = a
                .rotate_left(5)
                .wrapping_add(f)
                .wrapping_add(e)
                .wrapping_add(k)
                .wrapping_add(wi);
            e = d;
            d = c;
            c = b.rotate_left(30);
            b = a;
            a = temp;
        }
        h0 = h0.wrapping_add(a);
        h1 = h1.wrapping_add(b);
        h2 = h2.wrapping_add(c);
        h3 = h3.wrapping_add(d);
        h4 = h4.wrapping_add(e);
    }

    let mut out = [0u8; 20];
    out[0..4].copy_from_slice(&h0.to_be_bytes());
    out[4..8].copy_from_slice(&h1.to_be_bytes());
    out[8..12].copy_from_slice(&h2.to_be_bytes());
    out[12..16].copy_from_slice(&h3.to_be_bytes());
    out[16..20].copy_from_slice(&h4.to_be_bytes());
    out
}

fn base64_encode(bytes: &[u8]) -> String {
    const LUT: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let b0 = u32::from(chunk[0]);
        let b1 = if chunk.len() > 1 {
            u32::from(chunk[1])
        } else {
            0
        };
        let b2 = if chunk.len() > 2 {
            u32::from(chunk[2])
        } else {
            0
        };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(LUT[((n >> 18) & 63) as usize] as char);
        out.push(LUT[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 {
            LUT[((n >> 6) & 63) as usize] as char
        } else {
            '='
        });
        out.push(if chunk.len() > 2 {
            LUT[(n & 63) as usize] as char
        } else {
            '='
        });
    }
    out
}

fn ws_read_frame(r: &mut impl Read) -> std::io::Result<(u8, Vec<u8>)> {
    let mut hdr = [0u8; 2];
    r.read_exact(&mut hdr)?;
    let opcode = hdr[0] & 0x0F;
    let masked = (hdr[1] & 0x80) != 0;
    let mut len = usize::from(hdr[1] & 0x7F);
    if len == 126 {
        let mut ext = [0u8; 2];
        r.read_exact(&mut ext)?;
        len = usize::from(u16::from_be_bytes(ext));
    } else if len == 127 {
        let mut ext = [0u8; 8];
        r.read_exact(&mut ext)?;
        len = usize::try_from(u64::from_be_bytes(ext)).unwrap_or(0);
    }
    if len > (1 << 20) {
        return Err(std::io::Error::new(
            std::io::ErrorKind::InvalidData,
            "ws frame > 1MiB",
        ));
    }
    let mut mask = [0u8; 4];
    if masked {
        r.read_exact(&mut mask)?;
    }
    let mut payload = vec![0u8; len];
    r.read_exact(&mut payload)?;
    if masked {
        for (i, b) in payload.iter_mut().enumerate() {
            *b ^= mask[i & 3];
        }
    }
    Ok((opcode, payload))
}

fn ws_write_frame(w: &mut TcpStream, opcode: u8, payload: &[u8]) -> std::io::Result<()> {
    let mut hdr = Vec::with_capacity(10);
    hdr.push(0x80 | (opcode & 0x0F));
    if payload.len() < 126 {
        hdr.push(payload.len() as u8);
    } else if payload.len() <= 65535 {
        hdr.push(126);
        hdr.extend_from_slice(&(payload.len() as u16).to_be_bytes());
    } else {
        hdr.push(127);
        hdr.extend_from_slice(&(payload.len() as u64).to_be_bytes());
    }
    w.write_all(&hdr)?;
    w.write_all(payload)?;
    w.flush()
}

// ============================================================================
// 3. Local application server: page, health check and WebSocket relay
// ============================================================================

type WsPeer = Arc<Mutex<TcpStream>>;

struct AppServer {
    program_id: String,
    total_proven: bool,
    total_claimed: bool,
    page: Vec<u8>,
    page_path: String,
    ws_peers: RwLock<BTreeMap<String, WsPeer>>,
}

fn parse_query(q: &str) -> BTreeMap<String, String> {
    let mut map = BTreeMap::new();
    for pair in q.split('&') {
        if let Some((k, v)) = pair.split_once('=') {
            map.insert(k.to_owned(), v.replace("%20", " "));
        }
    }
    map
}

fn write_http_json(stream: &mut TcpStream, code: u16, body: &Value) {
    let raw = serde_json::to_vec(body).unwrap_or_default();
    let status = if code == 200 {
        "200 OK"
    } else {
        "400 Bad Request"
    };
    let hdr = format!(
        "HTTP/1.1 {status}\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
        raw.len()
    );
    let _ = stream.write_all(hdr.as_bytes());
    let _ = stream.write_all(&raw);
    let _ = stream.flush();
}

fn handle_client(app: &AppServer, mut stream: TcpStream) {
    let Ok(read_clone) = stream.try_clone() else {
        return;
    };
    let mut reader = BufReader::new(read_clone);
    let mut req_line = String::new();
    if reader.read_line(&mut req_line).is_err() || req_line.is_empty() {
        return;
    }
    let parts: Vec<&str> = req_line.split_whitespace().collect();
    if parts.len() < 2 {
        return;
    }
    let method = parts[0];
    let (path, query_str) = parts[1].split_once('?').unwrap_or((parts[1], ""));

    let mut headers = BTreeMap::new();
    loop {
        let mut line = String::new();
        if reader.read_line(&mut line).is_err() || line == "\r\n" || line.is_empty() {
            break;
        }
        if let Some((k, v)) = line.split_once(':') {
            headers.insert(k.trim().to_ascii_lowercase(), v.trim().to_owned());
        }
    }

    // RFC 6455 upgrade. Every text or binary frame goes to all other connected peers.
    if path == "/ws" {
        let Some(ws_key) = headers.get("sec-websocket-key") else {
            return;
        };
        let peer_id = parse_query(query_str)
            .remove("player_id")
            .unwrap_or_else(|| "anon".to_owned());
        let magic = format!("{ws_key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11");
        let accept = base64_encode(&sha1_digest(magic.as_bytes()));
        let resp = format!(
            "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n"
        );
        if stream.write_all(resp.as_bytes()).is_err() {
            return;
        }
        app.ws_peers
            .write()
            .unwrap()
            .insert(peer_id.clone(), Arc::new(Mutex::new(stream)));
        while let Ok((op, payload)) = ws_read_frame(&mut reader) {
            match op {
                0x8 => break,
                0x1 | 0x2 => {
                    let peers: Vec<WsPeer> = app
                        .ws_peers
                        .read()
                        .unwrap()
                        .iter()
                        .filter(|(id, _)| **id != peer_id)
                        .map(|(_, peer)| Arc::clone(peer))
                        .collect();
                    for peer in peers {
                        if let Ok(mut s) = peer.lock() {
                            let _ = ws_write_frame(&mut s, op, &payload);
                        }
                    }
                }
                _ => {}
            }
        }
        app.ws_peers.write().unwrap().remove(&peer_id);
        return;
    }

    if method == "GET" && (path == "/" || path == "/index.html" || path == app.page_path) {
        let hdr = format!(
            "HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            app.page.len()
        );
        let _ = stream.write_all(hdr.as_bytes());
        let _ = stream.write_all(&app.page);
        return;
    }

    if path == "/api/health" {
        write_http_json(
            &mut stream,
            200,
            &json!({
                "ok": true,
                "runtime": "baifai-register-vm-2.1",
                "baifai_program_id": app.program_id,
                "total_proven": app.total_proven,
                "total_claimed": app.total_claimed,
            }),
        );
        return;
    }

    write_http_json(&mut stream, 400, &json!({ "error": "unknown endpoint" }));
}

pub fn serve_baifai_app(
    bf_path: &Path,
    html_path: &Path,
    addr: &str,
) -> Result<(), Vec<Diagnostic>> {
    let raw_bf =
        std::fs::read(bf_path).map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
    let res = Compiler::without_cache().compile_bytes(&raw_bf, &bf_path.to_string_lossy());
    if !res.success() {
        return Err(res.diagnostics);
    }
    let module = res.module.unwrap();
    let mut cfg = VmConfig::pure_default();
    cfg.max_steps = 10_000_000;
    let tests = run_tests(&module, &cfg);
    for t in &tests {
        if !t.passed() {
            return Err(vec![Diagnostic::error(
                "E_TEST_ASSERT",
                format!("BAIFAI self-test '{}' failed at boot", t.name),
            )]);
        }
    }
    let html_bytes =
        std::fs::read(html_path).map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
    let listener =
        TcpListener::bind(addr).map_err(|e| vec![Diagnostic::error("E_IO", e.to_string())])?;
    println!(
        "BAIFAI 2.1 VM App Server online at http://{addr} (program {}, {} VM test suites passed)",
        &module.program_id()[..12],
        tests.len()
    );
    let page_name = html_path.file_name().unwrap_or_default().to_string_lossy();
    let app = Arc::new(AppServer {
        program_id: module.program_id(),
        total_proven: module.is_total_proven(),
        total_claimed: module.is_total_claimed(),
        page: html_bytes,
        page_path: format!("/{page_name}"),
        ws_peers: RwLock::new(BTreeMap::new()),
    });
    for incoming in listener.incoming().flatten() {
        let app = Arc::clone(&app);
        std::thread::spawn(move || handle_client(&app, incoming));
    }
    Ok(())
}
