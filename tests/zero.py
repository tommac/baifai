#!/usr/bin/env python3
"""Compare the BAIFAI-built `baifai` with the Rust one: same bytes, same output, same exit code.

    python3 tests/zero.py FREE RUST [--controls | --files GLOB [--sample N] | --others] [--guest COMPILER.bf] [--only TEXT] [--commands self-build,verify,...] [--limit PROCESSOR_SECONDS] [--jobs N]
        [--style text]

Each file is built by both programs. Every other command then runs on the module Rust built, so one wrong build does not hide other
differences, except `build-total`, which takes the source and also compares the program it writes. `--controls` takes the programs of
evolution/proof_controls.json, whose verdict is known, in place of the usual files, and `--files` takes any others, or the same N of them each time. `--others` compares the commands in OTHERS, with the files they write. Output is compared as it is; when only step counts differ, the line says `steps`, and `decimals` when only the digits of a percentage do. A test harness, not part of the product.
"""
import argparse, collections, concurrent.futures, glob, hashlib, json, math, os, pathlib, random, re, resource, signal, subprocess, sys, tempfile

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
bootstrap --output-stage2 {o}/boot.bf
verify {bf} --emit-smt2 --no-cache
run {bf} --trace --no-cache
bindgen {bf} --out {o}/bind --no-cache
sync --population evolution/population.json --state-dir {o}
evolve status
evolve verify-manifest
evolve quarantine
evolve cluster --population evolution/population.json --receipts evolution/epochs/epoch-002/receipts --min-identities 3
evolve cluster --population evolution/population.json --receipts {o}/changed --min-identities 3
evolve cluster --population evolution/population.json --receipts {o}/copied --min-identities 3
evolve score --receipts evolution/epochs/epoch-002/receipts --population evolution/population.json --out {o}/pop.json
evolve score --receipts {o}/changed --population evolution/population.json --out {o}/pop.json
evolve score --receipts {o}/copied --population evolution/population.json --out {o}/pop.json"""
STEPS = re.compile(rb'"((?:compile|contract|total|stage\d_to_stage\d|stage\d_to_stage\d_contract|stage2_self_check)_steps|steps)":\d+')
PERCENT = re.compile(rb'(_pct":-?\d+\.\d{1,2})\d*')  # BAIFAI has no floating point and gives two decimals


STYLES = {"json": ["--json"], "text": [], "pretty": ["--json", "--pretty"], "brief": ["--json", "--ai-brief"], "brief-text": ["--ai-brief"]}
style = STYLES["json"]


def styled(argv):
    return [y for x in argv for y in (style if x == "--json" else [x])]


def run(argv, limit):
    """exit code, output, errors and processor seconds; other work on the machine changes the wall clock, so the limit is in processor time too"""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        cap = lambda: resource.setrlimit(resource.RLIMIT_CPU, (math.ceil(limit), math.ceil(limit) + 1))
        child = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=err, preexec_fn=cap)
        _, status, used = os.wait4(child.pid, 0)
        child.returncode = code = os.waitstatus_to_exitcode(status)
        out.seek(0), err.seek(0)
        return "timeout" if code in (-signal.SIGXCPU, -signal.SIGKILL) else code, out.read(), err.read(), used.ru_utime + used.ru_stime


def verdict(rust, free):
    if rust[0] == "timeout" or free[0] == "timeout":
        return "both slow" if rust[0] == free[0] else "RUST SLOW" if rust[0] == "timeout" else "SLOW"
    if rust[0] != free[0]:
        return "EXIT %s/%s" % (rust[0], free[0])
    if rust[1:3] == free[1:3]:
        return "same"
    for name, pattern, text in (("steps", STEPS, b""), ("decimals", PERCENT, rb"\1")):
        if all(pattern.sub(text, a) == pattern.sub(text, b) for a, b in zip(rust[1:3], free[1:3])):
            return name
    return "OUTPUT"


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
                if "{bf}" in line:
                    run([rust, "self-build", "examples/packed.bfc", str(o / "in.bf"), "--compiler", guest], limit)
                done = run(styled([program, *(x.format(o=o, bf=o / "in.bf") for x in line.split()), "--json"]), limit)
                plain = lambda b: STEPS.sub(b"", b.replace(str(o).encode(), b"{o}"))
                got.append((done[0], plain(done[1]), plain(done[2]), {str(p.relative_to(o)): plain(p.read_bytes()) for p in sorted(o.rglob("*")) if p.is_file()}))
        r, f = got
        why = [n for n, x, y in zip(("exit", "output", "errors"), r, f) if x != y] + sorted(k for k in {*r[3], *f[3]} if r[3].get(k) != f[3].get(k))
        bad += bool(why)
        print(f"{'DIFFERENT' if why else 'same':10} exit {r[0]}/{f[0]}  {line}  {' '.join(why)}", flush=True)
    print("different:", bad, "of", len(OTHERS.splitlines()))
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("free"), ap.add_argument("rust")
    ap.add_argument("--guest", default="target/baifai/rebuilt.bf"), ap.add_argument("--only", default=""), ap.add_argument("--limit", type=float, default=50)
    ap.add_argument("--jobs", type=int, default=4), ap.add_argument("--commands", default=",".join(["self-build", *ON_MODULE, *ON_SOURCE])), ap.add_argument("--keep", default="")
    ap.add_argument("--controls", action="store_true"), ap.add_argument("--files", default=""), ap.add_argument("--sample", type=int, default=0), ap.add_argument("--others", action="store_true")
    ap.add_argument("--style", choices=STYLES, default="json", help="how the programs are asked to print")
    a = ap.parse_args()
    global style
    style = STYLES[a.style]
    free, rust, guest = (str(pathlib.Path(p).resolve()) for p in (a.free, a.rust, a.guest))
    os.environ["BAIFAI_COMPILER"] = guest
    names = [f for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for f in sorted(glob.glob("examples/" + pat, root_dir=ROOT))] if sys.version_info >= (3, 10) else \
            [str(p.relative_to(ROOT)) for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for p in sorted((ROOT / "examples").glob(pat))]
    if a.others:
        return others(rust, free, guest, a.limit, a.only)
    commands = a.commands.split(",")
    out = pathlib.Path(a.keep or tempfile.mkdtemp(prefix="zero-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    names, known = names + FILES, {}
    if a.files:
        names = sorted(glob.glob(str(ROOT / a.files), recursive=True))
        names = sorted(random.Random(1).sample(names, a.sample)) if a.sample else names
    if a.controls:
        for kind, cases in json.loads((ROOT / "evolution/proof_controls.json").read_text()).items():
            for case in cases if isinstance(cases, list) else []:
                path = out / f"{kind}_{case['name']}.bfc"
                path.write_text("!bf2 control\n" + case["source"] + "\n")
                known[str(path)] = [None] if kind == "accept" else case["expect"]
        names = list(known)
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
        got = []
        for program in (rust, free):
            made.unlink(missing_ok=True)
            got.append(run(styled([program, *argv]), a.limit) + (made.read_bytes() if made.exists() else None,))
        r, f = got
        v = verdict(r, f)
        if r[4] != f[4] and "slow" not in v.lower():
            v = "BYTES"
        if name in known and command == "build-total":
            for tag, x in (("Rust", r), ("BAIFAI", f)):
                code = None if x[0] == 0 or style[:1] != ["--json"] else json.loads(x[1] or x[2])["diagnostics"][0]["code"]
                if style[:1] == ["--json"] and code not in known[name]:
                    v = f"{tag} WRONG: {code}"
        if v not in ("same", "both slow", "decimals"):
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
            bad[command] += v not in ("same", "both slow", "decimals")
            print(f"{pathlib.Path(name).name if name in known else name:40} {command:11} {v:12} {tr:.1f}/{tf:.1f} s  {key}", flush=True)
    print("different:", {k: v for k, v in bad.items() if v} or "nothing", "| files in", out)
    return 1 if any(bad.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
