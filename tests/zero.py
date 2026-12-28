#!/usr/bin/env python3
"""Compare the BAIFAI-built `baifai` with the Rust one of version 2.2.0: same bytes, same output, same exit code.

    python3 tests/zero.py FREE RUST [--controls [--mutants N] | --files GLOB [--sample N] | --others] [--guest COMPILER.bf] [--only TEXT] [--commands self-build,verify,...] [--limit PROCESSOR_SECONDS] [--jobs N]
        [--style text]

The Rust one is built outside this repository, from the tag v2.2.0 (`make cross`). Each file is built by both programs. Every other command then runs on the module Rust built, so one wrong build does not hide other
differences, except `build-total`, which takes the source and also compares the program it writes. `--controls` takes the programs of
evolution/proof_controls.json, whose verdict is known, in place of the usual files, `--mutants` takes N variations of them, the same ones each time, and `--files` takes any others, or the same N of them each time. `--others` compares the commands in OTHERS, with the files they write (JSON files by value; of the texts on how to call a command only the exit code), the session file after each command of SESSION, and the cases of zero_cases.py: the answers of `serve`, `app-build` with its cache, token studies, modules with blocks in another order, modules that no encoder writes, modules with stored proofs, sources with wide and deep types, sources with types that do not fit, and files with a damaged byte. There, `words` means that only the text of a refusal differs, not its code. Output is compared as it is; when only step counts differ, the line says `steps`, and `decimals` when only the digits of a percentage do. FREE is asked for whole replies with `--full`, which RUST always gives. `reasons` stands for a refusal by the strict gate in which FREE says why functions are not proven and names each fault once, while RUST has one sentence for each function and for each one that calls it. A test harness, not part of the product.
"""
import argparse, base64, collections, concurrent.futures, ctypes, functools, glob, hashlib, json, math, os, pathlib, random, re, resource, shutil, signal, subprocess, sys, tempfile, time

import zero_cases

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ["experiments/pi3/kernel.bfc", "baifaiWbServer/server.bfc", "compiler/compiler.bf2.json", "tests/files.bfc", "bench/dripstone/grade.bfc",
         "dripstone/dripstone.bfc", "toolchain/ed25519.bfc"]
ON_MODULE = {
    "verify": ["verify", "{bf}", "--json", "--no-cache"], "run": ["run", "{bf}", "--json", "--no-cache"], "check": ["check", "{bf}", "--json", "--no-cache"],
    "inspect": ["inspect", "{bf}", "--json"], "source": ["inspect", "{bf}", "--source"], "graph": ["graph", "{bf}", "--json"],
    "strict": ["check", "{bf}", "--strict-total", "--json", "--no-cache"], "holes": ["holes", "{bf}", "--json"], "compact": ["compact", "{bf}", "--json"], "trace": ["trace", "{bf}", "{test}", "--json", "--no-cache"],
}
ON_SOURCE = {
    "build-total": ["build-total", "{src}", "{out}", "--json", "--no-cache"],
}
OTHERS = """schema
schema --guide int
schema --guide total
schema --guide core
query {bf} cas --no-cache
patch examples/holes.bf examples/fill-factorial-hole.patch.json {o}/a.bf --no-cache
commit {o}/holes.bf examples/fill-factorial-hole.patch.json {o}/b.bf --no-cache
patch {bf} {o}/unmet.json {o}/a.bf --no-cache
patch {bf} {o}/base.json {o}/a.bf --no-cache
patch {o}/holes.bf {o}/filled.json {o}/a.bf --no-cache
patch {o}/holes.bf {o}/block.json {o}/a.bf --no-cache
patch {o}/holes.bf {o}/region.json {o}/a.bf --no-cache
faults examples/core.bf --no-cache
faults examples/total_showcase.bf --limit 30 --no-cache
faults examples/total_showcase.bf --limit 20 --proof --no-cache
faults examples/holes.bf --no-cache
faults examples/core.bf --limit x
bootstrap --output-stage2 {o}/boot.bf
verify {bf} --emit-smt2 --no-cache
run {bf} --trace --no-cache
bindgen {bf} --out {o}/bind --no-cache
sync --population evolution/population.json --state-dir {o} --seed 3
evolve status
evolve status --state-dir {o} --population nosuch.json
evolve verify-manifest
evolve quarantine
evolve cluster --population evolution/population.json --receipts evolution/epochs/epoch-002/receipts --min-identities 3
evolve cluster --population evolution/population.json --receipts {o}/changed --min-identities 3
evolve cluster --population evolution/population.json --receipts {o}/copied --min-identities 3
evolve score --receipts evolution/epochs/epoch-002/receipts --population evolution/population.json --out {o}/pop.json
evolve score --receipts {o}/changed --population evolution/population.json --out {o}/pop.json
evolve score --receipts {o}/copied --population evolution/population.json --out {o}/pop.json
evolve report {bf} --fit minor-friction --friction-category x --out {o}/r.json
evolve report {bf} --friction-node nosuch
evolve replay evolution/epochs/epoch-002/receipts/total_showcase_bfc.receipt.json examples/total_showcase.bf
evolve replay evolution/epochs/epoch-002/receipts/total_showcase_bfc.receipt.json {bf}
evolve replay {o}/changed/b.receipt.json examples/total_showcase.bf
evolve keygen --out {o}/key.json
evolve recombine --out {o}/pop.json
evolve recombine --min-win-prob 0.01 --max-new 9 --out {o}/pop.json
evolve recombine --max-new 0 --genes-dir nosuch
evolve propose genes/prelude.math_ext
evolve propose genes/wire.type_aliases --dry-run
evolve propose {o}/genes/types/prelude.two
evolve propose {o}/genes/hash/prelude.two
evolve propose {o}/genes/tactic/tactic.x
evolve propose {o}/genes/false-proof/prelude.two --dry-run
evolve propose {o}/genes/false-refutation/prelude.two --dry-run
evolve propose {o}/genes/only-tested/prelude.two --dry-run
assemble examples/packed.bfc {o}/a.bf --no-cache --genes-dir {o}/genes/false-proof --gene prelude.two
assemble examples/packed.bfc {o}/a.bf --no-cache --genes-dir {o}/genes/false-refutation --gene prelude.two
assemble examples/packed.bfc {o}/a.bf --no-cache --genes-dir {o}/genes/only-tested --gene prelude.two
assemble examples/packed.bfc {o}/a.bf --no-cache --genes-dir {o}/genes/types --gene prelude.math_ext
assemble examples/packed.bfc {o}/a.bf --no-cache --gene nosuch
verify {bf} --no-cache --require-proven
check {bf} --strict-total --no-cache --guard net=@may
check {bf} --strict-total --no-cache --guard net=0011
check {bf} --strict-total --no-cache --guard net=#9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F
check {bf} --strict-total --no-cache --guard=net=9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F --guard=fs.write=9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F
check {bf} --strict-total --no-cache --guard net=9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F0
check {bf} --strict-total --no-cache --guard net
check {bf} --strict-total --no-cache --guard
check {bf} --strict-total --no-cache --guard diverge=9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F
check {bf} --guard net=9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F9F
check {bf} --limit 3
check {bf} other --no-cache
run {bf} --max-steps -1
bindgen {bf}
run
check --help
evolve --help
nosuch
--version"""
# a gene whose function returns a boolean where it promises an i64; its identity is right, so only the types are wrong
ILL_TYPED = bytes.fromhex("4241494641490002000000006f000000cbf655867aaa2249c91c6c7929533b6a2db1ca31e49ebd95ac5704c9a4da0626020000000167010201057374642e6600015efbc5c8f73e9f38e445aab429fffaf2a259414715e06047a8941200b19694931800000000010000000000000001010000010020040003010007000001005efbc5c8f73e9f38e445aab429fffaf2a259414715e06047a8941200b1969493")
SKETCH = "math.factorial_sketch"
PATCHES = {
    "unmet": {"expect_aliases": {"cas": None, "nosuch": "0" * 64, "encode": "#" + "1" * 64, "decode": "12"}, "expect_holes": [{"target": "nosuch", "hole_id": 0}, {"target": "cas", "hole_id": 7}], "operations": []},
    "base": {"base_program_id": "0" * 64, "operations": []},
    "filled": {"operations": [{"op": "fill_hole", "target": SKETCH, "hole_id": 5, "insts": [], "result": 1}]},
    "block": {"operations": [{"op": "patch_block", "target": SKETCH, "block": 77, "replacement": {"p": [], "i": [], "t": ["ret", 1]}}]},
    "region": {"operations": [{"op": "patch_block", "target": SKETCH, "region": "post", "block": 0, "replacement": {"p": [], "i": [], "t": ["ret", True]}}]},
}
COUNTERS = json.dumps({"strain_id": "main@2.0.0", "active_genes": [], "genes_exercised": [], "assemble_or_patch_attempts": 7, "failed_check_attempts": 2, "diagnostics_encountered": {"E_TYPE": 2},
                       "counterexamples_caught_by_verify": 1, "total_vm_steps": 900, "wire_bytes_per_node_avg": 51, "last_program_id": "0" * 64})
DAMAGED = ["examples/core.wire.json", "examples/packed.bfc", "examples/holes.wire.json", "examples/files.bfc", "examples/total_showcase.bfc"]
SESSION = """sync --population population.json --seed 7
assemble packed.bfc a.bf --no-cache
assemble wrong.bfc a.bf --no-cache
build-total wrong.bfc a.bf --no-cache
build-total packed.bfc a.bf --no-cache
run a.bf --no-cache
verify core.bf --no-cache
patch holes.bf fill-factorial-hole.patch.json p.bf --no-cache
commit holes.bf fill-factorial-hole.patch.json p.bf --no-cache --verify --run-affected
commit core.bf fill-factorial-hole.patch.json p.bf --no-cache
assemble packed.bfc a.bf --no-cache --gene nosuch"""
STEPS = re.compile(rb'"((?:compile|contract|total|stage\d_to_stage\d|stage\d_to_stage\d_contract|stage2_self_check)_steps|steps)": ?\d+')
UNPROVEN = re.compile(rb'"alias": ?"([^"]*)",\s*"code": ?"E_(?:TOTAL_UNPROVEN\w*|COUNTEREXAMPLE)"|^([^\s#:]+)[^\s:]*: error\[E_(?:TOTAL_UNPROVEN\w*|COUNTEREXAMPLE)\]', re.M)
WHOLE = {}  # what each program needs to give whole replies
PERCENT = re.compile(rb'(_pct": ?-?\d+)\.(\d+)')  # BAIFAI has no floating point and gives two decimals


STYLES = {"json": ["--json"], "text": [], "pretty": ["--json", "--pretty"], "brief": ["--json", "--ai-brief"], "brief-text": ["--ai-brief"]}
style = STYLES["json"]


def styled(argv):
    return [y for x in argv for y in (style if x == "--json" else [x])]


MEMORY = 3 << 30  # bytes for one program; a program without this limit took more than the machine had and crashed it


def footprint(pid):
    """bytes of memory a process holds, compressed ones too; macOS does not enforce a limit that the process is given"""
    if sys.platform != "darwin":
        return int(pathlib.Path(f"/proc/{pid}/statm").read_text().split()[1]) * resource.getpagesize()
    usage = (ctypes.c_uint64 * 64)()  # struct rusage_info_v0: a uuid of 16 bytes, then numbers, of which the eighth is ri_phys_footprint
    if ctypes.CDLL(None).proc_pid_rusage(pid, 0, ctypes.byref(usage)):
        raise ProcessLookupError(pid)
    return usage[2 + 7]


def run(argv, limit, cwd=ROOT, stdin=subprocess.DEVNULL, env=None):
    """exit code, output, errors and processor seconds; other work on the machine changes the wall clock, so the limit is in processor time too.
    A program that holds more than MEMORY bytes is stopped, which counts as `memory`"""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        cap = lambda: resource.setrlimit(resource.RLIMIT_CPU, (math.ceil(limit), math.ceil(limit) + 1))
        whole = [] if argv[1:2] == ["serve"] else WHOLE.get(argv[0], [])  # `serve` takes no options: its requests ask for everything themselves
        child = subprocess.Popen([*argv, *whole], cwd=cwd, stdin=stdin, stdout=out, stderr=err, preexec_fn=cap, env=env)
        full, wait = False, 0.001
        try:
            while not (found := os.wait4(child.pid, os.WNOHANG))[0]:
                try:
                    if footprint(child.pid) > MEMORY:
                        full = True
                        child.kill()
                except (ProcessLookupError, FileNotFoundError):
                    pass
                time.sleep(wait)
                wait = min(wait * 1.5, 0.05)
        except BaseException:
            child.kill()
            raise
        _, status, used = found
        child.returncode = code = os.waitstatus_to_exitcode(status)
        out.seek(0), err.seek(0)
        return "memory" if full else "timeout" if code in (-signal.SIGXCPU, -signal.SIGKILL) else code, out.read(), err.read(), used.ru_utime + used.ru_stime


def reasons(argv, rust, free):
    """whether the only difference can be the reasons of the strict gate: every function that FREE names is one that RUST refuses too"""
    r, f = ({a or b for a, b in UNPROVEN.findall(x[1] + x[2])} for x in (rust, free))
    return ("build-total" in argv or "--strict-total" in argv) and rust[0] == free[0] == 1 and bool(f) and f <= r


def verdict(rust, free, argv=()):
    stopped = [r[0] in ("timeout", "memory") for r in (rust, free)]
    if any(stopped):
        return "both slow" if all(stopped) else "RUST SLOW" if stopped[0] else "SLOW"
    if rust[0] != free[0]:
        return "EXIT %s/%s" % (rust[0], free[0])
    if rust[1:3] == free[1:3]:
        return "same"
    for name, pattern, text in (("steps", STEPS, b""), ("decimals", PERCENT, lambda m: m[1] + b"." + (m[2] + b"0")[:2])):
        if all(pattern.sub(text, a) == pattern.sub(text, b) for a, b in zip(rust[1:3], free[1:3])):
            return name
    return "reasons" if reasons(argv, rust, free) else "OUTPUT"


@functools.lru_cache
def claims(rust):
    """the modules of GENE_CLAIMS and their program ids"""
    made = []
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        for name, (text, proof) in zero_cases.GENE_CLAIMS.items():
            (pathlib.Path(t) / "m.bfc").write_text(text)
            run([rust, "self-build", "m.bfc", "m.bf", "--compiler", os.environ["BAIFAI_COMPILER"]], 20, t)
            graph = json.loads(run([rust, "graph", "m.bf", "--json"], 20, t)[1])
            made.append((name, zero_cases.claimed((pathlib.Path(t) / "m.bf").read_bytes(), [x["node_id"] for x in graph["nodes"]], proof), graph["program_id"]))
    return made


def genes(folder, rust):
    """folders with one gene each: it has to be refused, or its file claims something about its proofs"""
    program = "8d9c9e31b4dc795c86728120d7f95ca97a032d182ef3da3f18d1278f257a18c8"
    claim = [(name, "prelude.two", "prelude", ["std.f"], payload, identity) for name, payload, identity in claims(rust)]
    for name, slug, kind, exports, payload, identity in (*claim, ("types", "prelude.two", "prelude", ["std.f"], ILL_TYPED, program), ("hash", "prelude.two", "prelude", ["std.f"], ILL_TYPED, "0"),
                                                         ("tactic", "tactic.x", "verifier_tactic", ["tactic.nope"], None, "tactic.x")):
        text = lambda b: len(b).to_bytes(4, "little") + b
        digest = hashlib.sha256(b"BAIFAI2:GENE\0" + kind.encode() + b"\0" + len(exports).to_bytes(4, "little") + b"".join(text(e.encode()) for e in exports) + text(identity.encode())).hexdigest()
        gene = {"gene_id": "gene-" + digest[:16], "content_sha256": digest, "slug": slug, "class": kind, "description": "", "exports": exports, "metabolic": {"schema_tokens": 1, "payload_bytes": 1}}
        at = folder / name / slug
        at.mkdir(parents=True)
        if payload:
            (at / "p.bf").write_bytes(payload)
            gene["payload_file"] = "p.bf"
        (at / "gene.json").write_text(json.dumps(gene))


def session(rust, free, limit):
    """a series of commands in a folder with a session: the session file after each of them, but for the steps, which a compiled program does not count"""
    bad = 0
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        places = [pathlib.Path(t).resolve() / n for n in ("rust", "free")]
        for at in places:
            shutil.copytree(ROOT / "genes", at / "genes")
            for f in ("evolution/population.json", "examples/packed.bfc", "examples/holes.bf", "examples/core.bf", "examples/fill-factorial-hole.patch.json"):
                shutil.copy(ROOT / f, at)
            (at / "wrong.bfc").write_text("!bf2 m\nfn f(I)->I:(+ $0 true)\n")
        for line in SESSION.splitlines():
            done = [run(styled([program, *line.split(), "--json"]), limit, at) for program, at in zip((rust, free), places)]
            files = [re.sub(rb'"total_vm_steps": \d+', b"", (at / ".baifai-session.json").read_bytes()) for at in places]
            why = [n for n, same in (("exit", done[0][0] == done[1][0]), ("output", verdict(*done, line.split()) in ("same", "steps", "reasons")), ("session", files[0] == files[1])) if not same]
            bad += bool(why)
            print(f"{'DIFFERENT' if why else 'same':10} exit {done[0][0]}/{done[1][0]}  session: {line}  {' '.join(why)}", flush=True)
    return bad


def shape(reply):
    """a reply of `serve` without the text of its messages: its members in their order and all other values"""
    def bare(x, key=""):
        if isinstance(x, dict):
            return {k: bare(v, k) for k, v in x.items()}
        return [bare(v) for v in x] if isinstance(x, list) else "" if key in ("message", "error") and isinstance(x, str) else x
    try:
        return json.dumps(bare(json.loads(reply)))
    except ValueError:
        return reply


def daemon(rust, free, limit):
    """the answers of `serve` to the same requests, one by one, without the steps. `words` is a difference in the text of a message and nowhere else"""
    bad = total = 0
    for name, lines in zero_cases.requests(rust, ROOT).items():
        got = []
        for program in (rust, free):
            with tempfile.TemporaryDirectory(prefix="zero-") as o:
                ask = re.sub(r'("params": ?\{)(?=(")?)', lambda m: m[1] + '"full": true' + (", " if m[2] else ""), lines) if program in WHOLE else lines
                with tempfile.TemporaryFile() as asked:
                    asked.write(ask.replace("{o}", o).encode()), asked.seek(0)
                    r = run([program, "serve"], limit, stdin=asked)
                got.append((r[0], [STEPS.sub(b"", x.replace(o.encode(), b"{o}")) for x in r[1].splitlines()], r[2], {p.name: p.read_bytes() for p in pathlib.Path(o).iterdir()}))
        r, f = got
        same_ends = (r[0], r[2], r[3], len(r[1])) == (f[0], f[2], f[3], len(f[1]))
        print(f"{'same' if same_ends else 'DIFFERENT':10} serve {name}: {len(r[1])} answers, exit codes, files", flush=True)
        bad += not same_ends
        for i, (x, y) in enumerate(zip(r[1], f[1])):
            total += 1
            if x != y:
                alike = shape(x) == shape(y)
                bad += not alike
                print(f"{'words' if alike else 'DIFFERENT':10} serve {name} {(lines.splitlines()[i])[:150]}", flush=True)
    return bad, total


def apps(rust, free, limit):
    """`app-build` in one folder again and again, so that the cache counts; the modules it reports, the cache file and the files for other languages"""
    bad = 0
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        at = [pathlib.Path(t).resolve() / n / "app" for n in ("rust", "free")]
        text = {"dep_math": zero_cases.DEP, "root_app": zero_cases.APP}
        for name, changes in zero_cases.APPS:
            for file, (old, new) in changes.items():
                text[file] = text[file].replace(old, new)
            got = []
            for program, o in zip((rust, free), at):
                o.mkdir(parents=True, exist_ok=True)
                for file, x in text.items():
                    (o / f"{file}.bfp").write_text(x)
                r = run([program, "app-build", str(o / "root_app.bfp"), str(o / "out"), "--json"], limit)
                try:
                    report = json.loads(r[1] or r[2])
                except ValueError:
                    report = {"text": (r[1] + r[2]).decode(errors="replace")}
                cache = o / "out/.baifai-app-cache.json"
                keep = json.loads(cache.read_bytes()) if cache.exists() else {}
                made = [(str(pathlib.Path(f).relative_to(o)), hashlib.sha256(pathlib.Path(f).read_bytes()).hexdigest()) for f in report.get("emitted_files", [])]
                got.append((r[0], report.get("modules"), report.get("cached"), [d["code"] for d in report.get("diagnostics", [])], sorted(keep), keep.get("modules"), keep.get("root_program_id"), made))
            same = got[0] == got[1]
            bad += not same
            print(f"{'same' if same else 'DIFFERENT':10} exit {got[0][0]}/{got[1][0]}  app-build: {name}" + ("" if same else f"\n    {got[0]}\n    {got[1]}"), flush=True)
    return bad, len(zero_cases.APPS)


def studies(rust, free, limit):
    bad = total = 0
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        for name, argv in zero_cases.studies(pathlib.Path(t).resolve()):
            r, f = (run([program, *argv, "--json"], limit) for program in (rust, free))
            code = lambda x: re.findall(rb'"code": ?"[^"]*"', x[1] + x[2])
            why = "same" if r[:3] == f[:3] else "steps" if verdict(r, f) == "steps" else "words" if r[0] == f[0] != 0 and code(r) == code(f) else "DIFFERENT"
            total, bad = total + 1, bad + (why == "DIFFERENT")
            print(f"{why:10} exit {r[0]}/{f[0]}  {name}" + ("" if why in ("same", "steps") else f"\n    {(r[1] + r[2])[:300]}\n    {(f[1] + f[2])[:300]}"), flush=True)
    return bad, total


def reordered(rust, free, limit):
    """a register has to have its type before the block that uses it is checked, in whatever order the blocks are listed"""
    bad = total = 0
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        for name, text in zero_cases.REORDERED.items():
            path = pathlib.Path(t) / "a.bf"
            path.write_bytes(base64.b85decode(text))
            for argv in (["check"], ["check", "--strict-total"], ["verify"], ["run"]):
                r, f = (run([program, argv[0], str(path), *argv[1:], "--json", "--no-cache"], limit) for program in (rust, free))
                right = (r[0] == 0) == name.endswith("wadd")
                why = "DIFFERENT" if not right else "same" if r[:3] == f[:3] else "reasons" if reasons(argv, r, f) else "DIFFERENT"
                total, bad = total + 1, bad + (why == "DIFFERENT")
                print(f"{why:10} exit {r[0]}/{f[0]}  {' '.join(argv)}, blocks in another order: {name}" + ("" if right else "  Rust WRONG"), flush=True)
    return bad, total


FORGED = """check {m} --json --no-cache
check {m} --strict-total --json --no-cache
verify {m} --json --no-cache
run {m} --json --no-cache
inspect {m} --json
graph {m} --json
patch {m} none.json o.bf --json
commit {m} none.json o.bf --verify --json
assemble uses.bfc o.bf --json
build-total uses.bfc o.bf --json --no-cache
assemble names.bfc o.bf --link {m} --json"""


def forged(rust, free, limit):
    """a module whose ids, register numbers or groups are not its own is refused with the same code, wherever a command takes one"""
    bad = total = 0
    codes = lambda r: (r[0], sorted(set(re.findall(rb'"code": ?"([^"]*)"', r[1] + r[2]))))
    for name, (text, function) in zero_cases.FORGED.items():
        for line in FORGED.splitlines():
            got = []
            for program in (rust, free):
                with tempfile.TemporaryDirectory(prefix="zero-") as t:
                    d = pathlib.Path(t)
                    (d / "m.bf").write_bytes(base64.b85decode(text)), (d / "none.json").write_text('{"operations":[]}')
                    body = f"fn h({'I' if function == 'f' else 'B'})->I:(@{function} $0)\n"
                    (d / "uses.bfc").write_text(body + '!use "m.bf" *\n'), (d / "names.bfc").write_text("!bf2 m\n" + body)
                    got.append(codes(run([program, *(x.replace("{m}", "m.bf") for x in line.split())], limit, d)))
            right = (got[0][0] == 0) == (name == "good" and "--link" not in line)
            why = "same" if got[0] == got[1] and right else "DIFFERENT"
            total, bad = total + 1, bad + (why != "same")
            print(f"{why:10} exit {got[0][0]}/{got[1][0]}  {line}, module with {name}" + ("" if right else "  Rust WRONG"), flush=True)
    return bad, total


STORED = """inspect {m}
inspect {m} --source
graph {m}
query {m} f
query {m} h
query {m} t
holes {m}
compact {m}
check {m} --no-cache
check {m} --strict-total --no-cache
build-total uses.bfc uses.bf --no-cache
run {m} --no-cache
trace {m} t
run {m} --trust-verified-contracts --no-cache
run {m} --trace --trust-verified-contracts --no-cache
trace {m} t --trust-verified-contracts --no-cache
trace {m} u --trust-verified-contracts --no-cache
verify {m} --no-cache
verify {m} --write-certs --no-cache
patch {m} none.json none.bf --no-cache
patch {m} more.json more.bf --no-cache
patch {m} less.json less.bf --no-cache
commit {m} more.json commit.bf --verify --no-cache
inspect more.bf
graph less.bf
graph commit.bf"""


def stored(rust, free, limit):
    """what the commands say about proofs that are stored in a file, and what they keep of them"""
    bad = total = 0
    for name, text in zero_cases.PROOFS.items():
        with tempfile.TemporaryDirectory(prefix="zero-") as t:
            folders = [pathlib.Path(t).resolve() / x for x in "rf"]
            for d in folders:
                d.mkdir()
                (d / "m.bfc").write_text(text), (d / "uses.bfc").write_text('fn k(B)->I:(@f $0)\n!use "m.bf" *\n')
                for argv in (["self-build", "m.bfc", "m.bf", "--compiler", os.environ["BAIFAI_COMPILER"]], ["verify", "m.bf", "--write-certs"], ["build-total", "m.bfc", "total.bf"]):
                    if name == "false claims" and argv[0] == "verify":
                        nodes = json.loads(run([rust, "graph", "m.bf", "--json"], limit, d)[1])["nodes"]
                        (d / "m.bf").write_bytes(zero_cases.claimed((d / "m.bf").read_bytes(), [x["node_id"] for x in nodes if x["kind"] == "fn"], total=4))
                        continue
                    run([rust, *argv, "--no-cache"][:None if argv[0] != "self-build" else -1], limit, d)
                for change, patch in zero_cases.CHANGES.items():
                    (d / f"{change}.json").write_text(json.dumps(patch))
            for m in ("m.bf", "total.bf"):
                if not (folders[0] / m).exists():
                    continue
                for line in [x.replace("{m}", m) for x in STORED.splitlines()] + ["serve"]:
                    if line != "serve" and not any((d / line.split()[1]).exists() for d in folders):
                        continue  # both refused to write it
                    got, order = [], []
                    for program, d in zip((rust, free), folders):
                        with tempfile.TemporaryFile() as asked:
                            asked.write(zero_cases.stored(m).encode()), asked.seek(0)
                            r = run([program, *line.split(), *([] if line == "serve" else ["--json"])], limit, d, stdin=asked)
                        got.append(tuple(x.replace(str(d).encode(), b"{o}") if isinstance(x, bytes) else x for x in r))
                    files = [{p.name: p.read_bytes() for p in d.iterdir() if p.is_file()} for d in folders]
                    if line == "serve":
                        rows = [[STEPS.sub(b"", x) for x in g[1].splitlines()] for g in got]
                        why = [zero_cases.stored(m).splitlines()[i][:90] for i, (x, y) in enumerate(zip(*rows)) if x != y] + (["length"] if len(rows[0]) != len(rows[1]) else [])
                    else:
                        why = [] if verdict(*got, line.split()) in ("same", "steps", "decimals", "reasons") else ["output"]
                    wrong = sorted(k for k in {*files[0], *files[1]} if files[0].get(k) != files[1].get(k))
                    for k in wrong:
                        if k in files[0] and k in files[1] and len({run([rust, "graph", str(d / k), "--json"], limit)[1] for d in folders}) == 1:
                            order.append(f"{k}: a refutation has its fields in another order")
                        (folders[1] / k).write_bytes(files[0].get(k, b""))  # the next commands get the same files
                    why += [] if len(order) == len(wrong) else wrong
                    total, bad = total + 1, bad + bool(why)
                    print(f"{'DIFFERENT' if why else 'order' if order else 'same':10} exit {got[0][0]}/{got[1][0]}  {line} with stored proofs of {name}  {'; '.join(why or order)}", flush=True)
    return bad, total


def wide(rust, free, guest, limit):
    """both programs build the same module, or refuse, and give the same verdicts on it"""
    def one(case):
        name, text = case
        with tempfile.TemporaryDirectory(prefix="zero-") as t:
            d, got = pathlib.Path(t), []
            (d / "m.bfc").write_text("!bf2 m\n" + text + "\n")
            for i, program in enumerate((rust, free)):
                r = run([program, "self-build", "m.bfc", f"{i}.bf", "--compiler", guest, "--json"], limit, d)
                got.append((r[0], (d / f"{i}.bf").read_bytes() if (d / f"{i}.bf").exists() else b""))
            bad = ["self-build"] if got[0] != got[1] else []
            for argv in ("verify --no-cache", "check --strict-total --no-cache", "inspect", "inspect --source", "compact", "run --no-cache", "graph") if got[0][1] else ():
                command, *flags = argv.split()
                r, f = (run([program, command, "0.bf", *flags, *([] if "--source" in flags else ["--json"])], limit, d) for program in (rust, free))
                bad += [] if verdict(r, f, argv.split()) in ("same", "steps", "decimals", "reasons") else [argv]
            return bad, name, got[0][0]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        found = list(pool.map(one, zero_cases.wide().items()))
    for bad, name, code in found:
        print(f"{'DIFFERENT' if bad else 'same':10} exit {code}  source with {name}  {', '.join(bad)}", flush=True)
    return sum(bool(x[0]) for x in found), len(found)


def refused(rust, free, limit, only=""):
    """both programs refuse what is too large and calls of functions that are not there, and nothing else, in the same words"""
    found = total = 0
    for name, (file, contents, commands, *more) in {**zero_cases.names(), **zero_cases.malformed_modules(), **zero_cases.sizes(ROOT)}.items():
        if only not in name:
            continue
        with tempfile.TemporaryDirectory(prefix="zero-") as t:
            places, bad = [pathlib.Path(t).resolve() / n for n in ("rust", "free")], []
            for at in places:
                at.mkdir()
                for f, b in {file: contents, **(more[0] if more else {})}.items():
                    (at / f).write_bytes(b if isinstance(b, bytes) else b.encode())
            for argv in commands:
                argv = [{"FILE": file, "GUEST": os.environ["BAIFAI_COMPILER"]}.get(x, x) for x in argv] + ["--json"]
                if argv[0] != "assemble" and not all((at / argv[1]).exists() for at in places):
                    continue
                r, f = (run([program, *argv], limit, at) for program, at in zip((rust, free), places))
                got = verdict(r, f)
                if name.startswith(("number ", "JSON ")) and r[0] == f[0] == 1 and shape(r[1]) == shape(f[1]):
                    got = "same"  # Rust shows 1E5 as 100000.0 and names the column of what is no JSON
                if got not in ("same", "steps", "decimals"):
                    bad.append(f"{argv[0]} {got} {r[0]}/{f[0]}")
                    if only:
                        print(*((x[1] + x[2])[:600].decode(errors="replace") for x in (r, f)), sep="\n--\n")
            made = [{x.name: x.read_bytes() for x in at.iterdir() if x.is_file()} for at in places]
            bad += [f"file {n}" for n in sorted({*made[0], *made[1]}) if made[0].get(n) != made[1].get(n)]
        found, total = found + bool(bad), total + 1
        print(f"{'DIFFERENT' if bad else 'same':10} {name}  {', '.join(bad)}", flush=True)
    return found, total


def damaged_json(rust, free, limit, count=300):
    """both programs say the same of a module in JSON in which one value was changed"""
    found, modules = 0, []
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        d = pathlib.Path(t)
        for i, name in enumerate(DAMAGED):
            run([rust, "self-build", name, str(d / f"{i}.bf"), "--compiler", os.environ["BAIFAI_COMPILER"], "--allow-partial"], limit)
            modules.append((pathlib.Path(name).name, run([rust, "inspect", str(d / f"{i}.bf"), "--source"], limit)[1].decode()))
        def one(case):
            (i, (name, text)), got = case, []
            for program in (rust, free):
                (at := d / f"{i}-{len(got)}").mkdir()
                (at / "m.bf2.json").write_text(text)
                got.append((run([program, "assemble", "m.bf2.json", "o.bf", "--allow-partial", "--no-cache", "--json"], limit, at), (at / "o.bf").read_bytes() if (at / "o.bf").exists() else b""))
            return name, verdict(got[0][0], got[1][0]) if got[0][1] == got[1][1] else "other module", got
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            for name, what, got in pool.map(one, enumerate(zero_cases.damaged_json(modules, count))):
                found += (bad := what not in ("same", "steps", "decimals"))
                print(f"{'DIFFERENT' if bad else 'same':10} exit {got[0][0][0]}/{got[1][0][0]}  changed JSON of {name}  {what if bad else ''}", flush=True)
                if bad:
                    print(*("    " + (x[0][1] + x[0][2])[:400].decode(errors="replace") for x in got), sep="\n")
    return found, count


def misspelt(rust, free, limit, files=None, count=60):
    """both programs name the same place when a program calls functions that are not there"""
    found = 0
    for name, text in zero_cases.misspelt([(p, p.read_text()) for p in files or sorted((ROOT / "examples").glob("*.bfc"))], count):
        with tempfile.TemporaryDirectory(prefix="zero-") as t:
            (at := pathlib.Path(t) / name.name).write_text(text)
            r, f = (run([program, "assemble", str(at), t + "/o.bf", "--no-cache", "--json"], limit) for program in (rust, free))
        got = verdict(r, f)
        found += got != "same"
        print(f"{'same' if got == 'same' else 'DIFFERENT':10} misspelt {name.name}  {'' if got == 'same' else got}", flush=True)
        if got != "same":
            print(*("    " + (x[1] + x[2])[:400].decode(errors="replace") for x in (r, f)), sep="\n")
    return found, count


def memory(rust, free, limit):
    """a memory setting that is no number is refused before anything runs; `--help` and a wrong call come first"""
    found = total = 0
    for value in ("8192", "+9000", "", "0x10", "-1", "1.5", "2 GB", "99999999999999999999999", "+"):
        for line in ("inspect examples/core.bf --json", "inspect examples/core.bf", "inspect", "check --help"):
            r, f = (run([program, *line.split()], limit, env={**os.environ, "BAIFAI_MAX_MEMORY": value}) for program in (rust, free))
            alike = r[0] == f[0] and (r[0] == 2 or "--help" in line or verdict(r, f) == "same")
            found, total = found + (not alike), total + 1
            print(f"{'same' if alike else 'DIFFERENT':10} BAIFAI_MAX_MEMORY={value!r} {line}  exit {r[0]}/{f[0]}", flush=True)
    with tempfile.TemporaryDirectory(prefix="zero-") as t:  # a list of so many lists
        for value, code, count in (("60", 1, 3000000), ("60", 0, 1000), ("2500", 0, 10000)):
            (at := pathlib.Path(t) / "m.bfc").write_text(f"!bf2 m\nfn s([[I]] I)->[[I]]:(list_push $0 (list I $1 $1 $1))\ntest t:(assert (== (list_len (fold (range 0 {count}) (list_new [I]) @s)) {count}))\n")
            run([rust, "assemble", str(at), t + "/m.bf"], limit)
            r, f = (run([program, "run", t + "/m.bf", "--max-steps", "1000000000", "--json", "--no-cache"], limit, env={**os.environ, "BAIFAI_MAX_MEMORY": value}) for program in (rust, free))
            alike = r[0] == f[0] == code and verdict(r, f) in ("same", "steps")
            found, total = found + (not alike), total + 1
            print(f"{'same' if alike else 'DIFFERENT':10} BAIFAI_MAX_MEMORY={value!r} run of a test that makes {count} lists  exit {r[0]}/{f[0]}", flush=True)
    return found, total


def damaged(rust, free, guest, limit, count=400):
    """a file with one byte changed or cut out, and the checksum corrected, is refused with the same code or read as the same module"""
    rnd, found = random.Random(1), 0
    with tempfile.TemporaryDirectory(prefix="zero-") as t:
        d = pathlib.Path(t)
        for i, name in enumerate(DAMAGED):
            run([rust, "self-build", name, str(d / f"{i}.bf"), "--compiler", guest, "--allow-partial"], limit)
        whole = [(d / f"{i}.bf").read_bytes() for i in range(len(DAMAGED))]
        for i in range(count):
            file = bytearray(rnd.choice(whole))
            at = rnd.choice([8, 9, *range(48, len(file))] if i % 4 else range(48, min(len(file), 200)))
            file[at:at + 1] = b"" if at >= 48 and i % 5 == 0 else bytes([rnd.choice([file[at] ^ 1, file[at] ^ 128, 255, 0, rnd.randrange(256)])])
            file[12:16], file[16:48] = (len(file) - 48).to_bytes(4, "little"), hashlib.sha256(file[48:]).digest()
            (d / "m.bf").write_bytes(file)
            for argv in (["check", "m.bf", "--json", "--no-cache"], ["inspect", "m.bf", "--json"]):
                r, f = (run([p, *argv], limit, d) for p in (rust, free))
                if r[:3] != f[:3]:
                    codes = [(x[0], re.findall(rb'"code": ?"[^"]*"', x[1] + x[2])) for x in (r, f)]
                    words = r[0] != 0 and codes[0] == codes[1]
                    found += not words
                    print(f"{'words' if words else 'DIFFERENT':10} damaged file {i}, byte {at}: {' '.join(argv)}\n    {(r[1] + r[2])[:300]}\n    {(f[1] + f[2])[:300]}", flush=True)
    return found, 2 * count


def unfinished(rust, free, guest, limit):
    """both programs refuse a source with a wrong operand or a wrong use of its result in the same words"""
    found = 0
    for name, text in zero_cases.UNFINISHED.items():
        with tempfile.TemporaryDirectory(prefix="zero-") as t:
            d = pathlib.Path(t)
            (d / "m.bfc").write_text("!bf2 m\n" + text + "\n")
            calls = [[c, "m.bfc", "o.bf", *more, *flag] for c, more in (("self-build", ["--compiler", guest]), ("build-total", ["--no-cache"])) for flag in (["--json"], [])]
            bad = [argv[0] for argv in calls if len({run([p, *argv], limit, d)[:3] for p in (rust, free)}) > 1]
            found += bool(bad)
            print(f"{'DIFFERENT' if bad else 'same':10} refusal of {name}  {' '.join(bad)}", flush=True)
    return found, len(zero_cases.UNFINISHED)


def policy():
    """the program carries a copy of the text of evolution/model_scope.bfc, because BAIFAI cannot take a constant from a file"""
    line = next(x for x in (ROOT / "toolchain/driver.bfc").read_text().splitlines() if x.startswith("fn SCOPE_POLICY()->S:"))
    same = json.loads(line.split(":", 1)[1].strip()) == (ROOT / "evolution/model_scope.bfc").read_text()
    print("same      " if same else "DIFFERENT ", "copy of evolution/model_scope.bfc in the program", flush=True)
    return not same, 1


def others(rust, free, guest, limit, only):
    """the remaining commands, each in a folder of its own that is compared afterwards; `changed` holds a good receipt
    and one whose signature was altered, `copied` the same with the signature of the good one"""
    bad = 0
    for line in [x for x in OTHERS.splitlines() if only in x]:
        got = []
        for program in (rust, free):
            with tempfile.TemporaryDirectory(prefix="zero-") as o:
                o = pathlib.Path(o).resolve()
                (o / "holes.bf").write_bytes((ROOT / "examples/holes.bf").read_bytes())
                texts = [(ROOT / f"evolution/epochs/epoch-002/receipts/{n}.receipt.json").read_text() for n in ("selfhost_bootstrap", "total_showcase_bfc")]
                good, other = (json.loads(t) for t in texts)
                for folder, value in (("changed", ("0" if other["signature"]["signature_hex"][0] != "0" else "1") + other["signature"]["signature_hex"][1:]),
                                      ("copied", good["signature"]["signature_hex"])):
                    (o / folder).mkdir()
                    (o / folder / "a.receipt.json").write_text(texts[0])
                    (o / folder / "b.receipt.json").write_text(texts[1].replace(other["signature"]["signature_hex"], value))
                genes(o / "genes", rust)
                for name, patch in PATCHES.items():
                    (o / f"{name}.json").write_text(json.dumps(patch))
                if "{bf}" in line:
                    run([rust, "self-build", "examples/packed.bfc", str(o / "in.bf"), "--compiler", guest], limit)
                at = ROOT
                if line.startswith("evolve report"):  # it repeats the counters of the session, which any other run in the same folder changes
                    at = o / "session"
                    at.mkdir()
                    (at / ".baifai-session.json").write_text(COUNTERS)
                done = run(styled([program, *(x.format(o=o, bf=o / "in.bf") for x in line.split()), "--json"]), limit, at)
                plain = lambda b: STEPS.sub(b"", b.replace(str(o).encode(), b"{o}"))
                if "keygen" in line:  # a new key each time
                    plain = lambda b: re.sub(rb"[0-9a-f]{16,}", b"", b.replace(str(o).encode(), b"{o}"))
                content = lambda p: json.loads(plain(p.read_bytes()) if "keygen" in line else p.read_bytes()) if p.suffix == ".json" else plain(p.read_bytes())
                got.append((done[0], plain(done[1]), plain(done[2]), {str(p.relative_to(o)): content(p) for p in sorted(o.rglob("*")) if p.is_file()}))
        r, f = got
        if r[0] == f[0] == 2 or r[0] == f[0] == 0 and "--help" in line:  # how to call a command, in the words of each program
            r, f = ((x[0], b"", b"", x[3]) for x in (r, f))
        if reasons(line.split(), r, f):
            f = (*r[:3], f[3])
        why = [n for n, x, y in zip(("exit", "output", "errors"), r, f) if x != y] + sorted(k for k in {*r[3], *f[3]} if r[3].get(k) != f[3].get(k))
        bad += bool(why)
        print(f"{'DIFFERENT' if why else 'same':10} exit {r[0]}/{f[0]}  {line}  {' '.join(why)}", flush=True)
    count = len(OTHERS.splitlines())
    if not only:
        bad, count = bad + session(rust, free, limit), count + len(SESSION.splitlines())
        for more in (daemon(rust, free, limit), apps(rust, free, limit), studies(rust, free, limit), reordered(rust, free, limit), forged(rust, free, limit), stored(rust, free, limit), wide(rust, free, guest, limit), refused(rust, free, limit), misspelt(rust, free, limit), damaged_json(rust, free, limit), memory(rust, free, limit), unfinished(rust, free, guest, limit), damaged(rust, free, guest, limit), policy()):
            bad, count = bad + more[0], count + more[1]
    print("different:", bad, "of", count)
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("free"), ap.add_argument("rust")
    ap.add_argument("--guest", default="target/baifai/rebuilt.bf"), ap.add_argument("--only", default=""), ap.add_argument("--limit", type=float, default=50)
    ap.add_argument("--jobs", type=int, default=4), ap.add_argument("--commands", default=",".join(["self-build", *ON_MODULE, *ON_SOURCE])), ap.add_argument("--keep", default="")
    ap.add_argument("--controls", action="store_true"), ap.add_argument("--mutants", type=int, default=0), ap.add_argument("--files", default=""), ap.add_argument("--sample", type=int, default=0), ap.add_argument("--others", action="store_true")
    ap.add_argument("--style", choices=STYLES, default="json", help="how the programs are asked to print")
    a = ap.parse_args()
    global style
    style = STYLES[a.style]
    free, rust, guest = (str(pathlib.Path(p).resolve()) for p in (a.free, a.rust, a.guest))
    os.environ["BAIFAI_COMPILER"] = guest
    WHOLE[free] = ["--full"]
    names = [f for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for f in sorted(glob.glob("examples/" + pat, root_dir=ROOT))] if sys.version_info >= (3, 10) else \
            [str(p.relative_to(ROOT)) for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for p in sorted((ROOT / "examples").glob(pat))]
    if a.others:
        return others(rust, free, guest, a.limit, a.only)
    commands = a.commands.split(",")
    out = pathlib.Path(a.keep or tempfile.mkdtemp(prefix="zero-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    names, known, allowed = names + FILES, {}, {}
    if a.files:
        names = sorted(glob.glob(str(ROOT / a.files), recursive=True))
        names = sorted(random.Random(1).sample(names, a.sample)) if a.sample else names
    if a.controls:
        for kind, cases in json.loads((ROOT / "evolution/proof_controls.json").read_text()).items():
            for case in cases if isinstance(cases, list) else []:
                path = out / f"{kind}_{case['name']}.bfc"
                path.write_text("!bf2 control\n" + case["source"] + "\n")
                known[str(path)] = [None] if kind == "accept" else case["expect"]
                allowed[str(path)] = [f"--guard={effect}={node}" for effect, node in case.get("guard", {}).items()]
        names = list(known)
        if a.mutants:
            names = []
            for i, (name, text) in enumerate(zero_cases.mutants([(p, pathlib.Path(p).read_text()) for p in known], a.mutants)):
                names.append(str(out / f"{i:04d}_{pathlib.Path(name).name}"))
                pathlib.Path(names[-1]).write_text(text)
            known = {}
    names = [f for f in names if a.only in f and (ROOT / f).exists()]
    bad = collections.Counter()

    def build(name):
        key, got = hashlib.sha256(name.encode()).hexdigest()[:10], {}
        for tag, program in (("rust", rust), ("free", free)):
            path = out / f"{key}.bf"  # one name for both, because the report repeats it
            path.unlink(missing_ok=True)
            if tag == "free" and "self-build" not in commands:
                break
            got[tag] = run([program, "self-build", name, str(path), "--compiler", guest, "--max-steps", "3000000000", *style], a.limit)
            if path.exists():
                path.replace(out / f"{key}.{tag}.bf")
                got[tag + " bytes"] = (out / f"{key}.{tag}.bf").read_bytes()
        return name, key, got

    def both(job):
        name, key, command = job
        made = out / f"{key}.{command}.bf"
        test = "no such test"
        if command == "trace":  # the first test that `run` lists
            listed = re.search(rb'"tests":\[\{.*?"name":"([^"]+)"', run([rust, "run", str(out / f"{key}.rust.bf"), "--json", "--no-cache"], a.limit)[1])
            test = listed.group(1).decode() if listed else test
        argv = [x.format(bf=out / f"{key}.rust.bf", src=name, out=made, test=test) for x in {**ON_MODULE, **ON_SOURCE}[command]]
        argv += allowed.get(name, []) if command == "build-total" else []
        got = []
        for program in (rust, free):
            made.unlink(missing_ok=True)
            got.append(run(styled([program, *argv]), a.limit) + (made.read_bytes() if made.exists() else None,))
        r, f = got
        v = verdict(r, f, argv)
        if r[4] != f[4] and "slow" not in v.lower():
            v = "BYTES"
        if name in known and command == "build-total":
            for tag, x in (("Rust", r), ("BAIFAI", f)):
                code = None if x[0] == 0 or style[:1] != ["--json"] else json.loads(x[1] or x[2])["diagnostics"][0]["code"]
                if style[:1] == ["--json"] and code not in known[name]:
                    v = f"{tag} WRONG: {code}"
        if v not in ("same", "both slow", "decimals", "reasons"):
            for tag, x in (("rust", r), ("free", f)):
                (out / f"{key}.{command}.{tag}").write_bytes(x[1] + b"\n--- stderr\n" + x[2])
        return name, key, command, v, r[3], f[3]

    with concurrent.futures.ThreadPoolExecutor(a.jobs) as pool:
        jobs = []
        for name, key, got in pool.map(build, names):
            if "free" in got:
                r, f = got["rust"], got["free"]
                same = got.get("rust bytes") == got.get("free bytes")
                v = verdict(r, f)
                bad["bytes"] += not same
                bad["refusals"] += same and "rust bytes" not in got and v != "same"
                print(f"{name:40} self-build {'SAME BYTES' if same and 'rust bytes' in got else 'both refuse' if same else 'DIFFERENT'}  report {v}  {r[3]:.1f}/{f[3]:.1f} s"
                      + ("" if same else "  " + (f[1] + f[2])[:200].decode(errors="replace")), flush=True)
            jobs += [(name, key, c) for c in commands if c in ON_SOURCE or c in ON_MODULE and (out / f"{key}.rust.bf").exists()]
        for name, key, command, v, tr, tf in pool.map(both, jobs):
            bad[command] += v not in ("same", "both slow", "decimals", "reasons")
            print(f"{pathlib.Path(name).name if name in known else name:40} {command:11} {v:12} {tr:.1f}/{tf:.1f} s  {key}", flush=True)
    print("different:", {k: v for k, v in bad.items() if v} or "nothing", "| files in", out)
    return 1 if any(bad.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
