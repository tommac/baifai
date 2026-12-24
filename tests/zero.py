#!/usr/bin/env python3
"""Compare the BAIFAI-built `baifai` with the Rust one: same bytes, same output, same exit code.

    python3 tests/zero.py FREE RUST [--guest COMPILER.bf] [--only TEXT] [--commands self-build,verify,...] [--limit SECONDS] [--jobs N]

Each file is built by both programs. Every other command then runs on the module Rust built, so one wrong build does not hide other
differences. Output is compared as it is; when only step counts differ, the line says `steps`, and `decimals` when only the digits of a percentage do. A test harness, not part of the product.
"""
import argparse, collections, concurrent.futures, glob, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILES = ["experiments/pi3/kernel.bfc", "baifaiWbServer/server.bfc", "compiler/compiler.bf2.json", "tests/files.bfc", "bench/dripstone/grade.bfc",
         "dripstone/dripstone.bfc", "toolchain/ed25519.bfc"]
ON_MODULE = {
    "verify": ["verify", "{bf}", "--json", "--no-cache"], "run": ["run", "{bf}", "--json", "--no-cache"], "check": ["check", "{bf}", "--json", "--no-cache"],
    "inspect": ["inspect", "{bf}", "--json"], "source": ["inspect", "{bf}", "--source"], "graph": ["graph", "{bf}", "--json"],
    "holes": ["holes", "{bf}", "--json"], "compact": ["compact", "{bf}", "--json"], "trace": ["trace", "{bf}", "--json"],
}
STEPS = re.compile(rb'"(compile_steps|contract_steps|steps)":\d+')
PERCENT = re.compile(rb'(_pct":-?\d+\.\d{1,2})\d*')  # BAIFAI has no floating point and gives two decimals


def run(argv, limit):
    start = time.time()
    try:
        done = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=limit)
        return done.returncode, done.stdout, done.stderr, time.time() - start
    except subprocess.TimeoutExpired:
        return "timeout", b"", b"", time.time() - start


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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("free"), ap.add_argument("rust")
    ap.add_argument("--guest", default="target/baifai/rebuilt.bf"), ap.add_argument("--only", default=""), ap.add_argument("--limit", type=float, default=50)
    ap.add_argument("--jobs", type=int, default=4), ap.add_argument("--commands", default=",".join(["self-build", *ON_MODULE])), ap.add_argument("--keep", default="")
    a = ap.parse_args()
    free, rust, guest = (str(pathlib.Path(p).resolve()) for p in (a.free, a.rust, a.guest))
    os.environ["BAIFAI_COMPILER"] = guest
    names = [f for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for f in sorted(glob.glob("examples/" + pat, root_dir=ROOT))] if sys.version_info >= (3, 10) else \
            [str(p.relative_to(ROOT)) for pat in ("*.bfc", "*.bfp", "*.bf2.json", "*.wire.json") for p in sorted((ROOT / "examples").glob(pat))]
    names = [f for f in names + FILES if a.only in f and (ROOT / f).exists()]
    commands = a.commands.split(",")
    out = pathlib.Path(a.keep or tempfile.mkdtemp(prefix="zero-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    bad = collections.Counter()

    def build(name):
        key, got = hashlib.sha256(name.encode()).hexdigest()[:10], {}
        for tag, program in (("rust", rust), ("free", free)):
            path = out / f"{key}.bf"  # one name for both, because the report repeats it
            path.unlink(missing_ok=True)
            if tag == "free" and "self-build" not in commands:
                break
            got[tag] = run([program, "self-build", name, str(path), "--compiler", guest, "--max-steps", "3000000000", "--json"], a.limit)
            if path.exists():
                path.replace(out / f"{key}.{tag}.bf")
                got[tag + " bytes"] = (out / f"{key}.{tag}.bf").read_bytes()
        return name, key, got

    def both(job):
        name, key, command = job
        argv = [x.format(bf=out / f"{key}.rust.bf") for x in ON_MODULE[command]]
        r, f = run([rust, *argv], a.limit), run([free, *argv], a.limit)
        v = verdict(r, f)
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
                print(f"{name:40} self-build {'SAME BYTES' if same and 'rust bytes' in got else 'both refuse' if same else 'DIFFERENT'}  report {v}  {r[3]:.1f}/{f[3]:.1f} s"
                      + ("" if same else "  " + (f[1] + f[2])[:200].decode(errors="replace")), flush=True)
            if "rust bytes" in got:
                jobs += [(name, key, c) for c in commands if c in ON_MODULE]
        for name, key, command, v, tr, tf in pool.map(both, jobs):
            bad[command] += v not in ("same", "both slow", "decimals")
            print(f"{name:40} {command:10} {v:12} {tr:.1f}/{tf:.1f} s  {key}", flush=True)
    print("different:", {k: v for k, v in bad.items() if v} or "nothing", "| files in", out)
    return 1 if any(bad.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
