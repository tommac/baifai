#!/usr/bin/env python3
"""Does `evolve quarantine` notice what it says it checks, and do `evolve score`, `recombine` and `status` refuse a population that was tampered with?

    python3 tests/quarantine.py BAIFAI COMPILER.bf [--rust RUST] [--only TEXT]

Each case plants one fault in a copy of the committed repository without its Rust files, and the answer must be the code written here, or none. The
copy pins COMPILER.bf in evolution/meta_manifest.json. With --rust, the Rust program judges the same fault in a copy that has the Rust files, which it
wants, and its verdict must be the same, except where a case says why not. Every program runs under the memory limit of tests/zero.py. A test
harness, not part of the product.
"""
import argparse, hashlib, io, json, os, pathlib, re, shutil, subprocess, sys, tarfile, tempfile

import zero

ROOT = pathlib.Path(__file__).resolve().parent.parent
PARTS = ["evolution", "genes", "examples", "src", "tests", "Cargo.toml", "Cargo.lock"]
RUST_FILE = re.compile(r"(^|/)(Cargo\.(toml|lock)|[^/]*\.rs)$")
RECEIPT, PEOPLE, GOLDEN = "evolution/epochs/epoch-001/receipts/raytracer_baseline.receipt.json", "evolution/population.json", "examples/core.bf"
FAILS, REFUTED = "fn f(I)->I:(w+ $0 1)\ntest t:(assert (== (@f 1) 3))\n", "fn f(I)->I ! (> $ret $0):(w+ $0 1)\ntest t:(assert (== (@f 1) 2))\n"


def edit(path, change):
    def run(d):
        data = json.loads((d / path).read_text())
        change(data)
        (d / path).write_text(json.dumps(data, indent=2))
    return run


def put(path, data):
    def run(d):
        (d / path).parent.mkdir(parents=True, exist_ok=True)
        (d / path).write_bytes(data(d) if callable(data) else data)
    return run


def raise_first_number(node):
    for key, value in node.items():
        if type(value) is int:
            node[key] = value + 1
            return True
        if isinstance(value, dict) and raise_first_number(value):
            return True


def other_signature(node):
    text = node["signature"]["signature_hex"]
    node["signature"]["signature_hex"] = ("1" if text[0] == "0" else "0") + text[1:]


def move(a, b): return lambda d: (d / a).rename(d / b)
def both(*steps): return lambda d: [step(d) for step in steps]
def flipped(path, at): return lambda d: (lambda b: b[:at] + bytes([b[at] ^ 1]) + b[at + 1:])((d / path).read_bytes())
def pr(branch, *files): return ["--pr-branch=" + branch, *("--changed-file=" + f for f in files)]


def cases(built, gene, payload):
    """name: (fault, arguments, expected code or None, why Rust says something else or None)"""
    other = RECEIPT.replace(".receipt.json", ".json")
    ours = "Rust does not look for it"
    return {
        "nothing": (None, [], None, None),
        "receipt, number": (edit(RECEIPT, raise_first_number), [], "E_RECEIPT_VERSION", None),
        "receipt, signature": (edit(RECEIPT, other_signature), [], "E_CRYPTO_BAD_SIGNATURE", None),
        "receipt, unsigned": (edit(RECEIPT, lambda r: r.pop("signature")), [], "E_RECEIPT_UNSIGNED", None),
        "receipt, not JSON": (put(RECEIPT, b'{"a":'), [], "E_JSON", None),
        "receipt, other name": (move(RECEIPT, other), [], None, None),
        "receipt, other name and number": (both(edit(RECEIPT, raise_first_number), move(RECEIPT, other)), [], "E_RECEIPT_VERSION", None),
        "receipts, folder closed": (lambda d: (d / RECEIPT).parent.chmod(0), [], "E_IO", "Rust leaves them out and passes"),
        "population, number": (edit(PEOPLE, raise_first_number), [], "E_EVOLVE_VERSION", None),
        "population, none": (move(PEOPLE, "gone"), [], "E_IO", None),
        "gene, text": (edit(f"genes/{gene}/gene.json", lambda g: g.update({next(k for k in g if isinstance(g[k], str)): "x"})), [], "E_GENE_HASH", None),
        "gene, module": (put(payload, flipped(payload, 300)), [], "E_MODULE_INTEGRITY", None),
        "gene, none": (move(f"genes/{gene}", "gone"), [], "E_SUPPLY_CHAIN_MISSING_GENE", None),
        "genes, none": (move("genes", "gone"), [], "E_SUPPLY_CHAIN_MISSING_GENE", None),
        "golden, byte": (put(GOLDEN, flipped(GOLDEN, 900)), [], "E_MODULE_INTEGRITY", None),
        "golden, cut": (put(GOLDEN, lambda d: (d / GOLDEN).read_bytes()[:700]), [], "E_MODULE_LENGTH", None),
        "golden, test fails": (put(GOLDEN, built[FAILS]), [], "E_TEST_ASSERT", None),
        "golden, refuted": (put("examples/zz.bf", built[REFUTED]), [], "E_COUNTEREXAMPLE", None),
        "Rust file": (put("genes/target/deep/a.rs", b""), [], "E_QUARANTINE_RUST_FORBIDDEN", ours),
        "Cargo file": (put("examples/x/Cargo.toml", b""), [], "E_QUARANTINE_RUST_FORBIDDEN", ours),
        "link to nothing": (lambda d: (d / "evolution/link").symlink_to("nowhere"), [], "E_IO", ours),
        "link in a circle": (lambda d: (d / "examples/round").symlink_to(".", target_is_directory=True), [], "E_IO", ours),
        "ignored folder": (put("target/a.rs", b""), [], None, None),
        "request, gene": (None, pr("gene/a.b", "genes/a.b/gene.json"), None, None),
        "request, gene and more": (None, pr("gene/a.b", "genes/a.b/x", "Makefile"), "E_SUPPLY_CHAIN_PR_BOUNDARY", None),
        "request, receipt": (None, pr("receipt/x", "evolution/epochs/e/receipts/a.receipt.json"), None, None),
        "request, receipt and population": (None, pr("receipt/x", PEOPLE), "E_SUPPLY_CHAIN_PR_BOUNDARY", None),
        "request, epoch": (None, pr("refs/heads/epoch/3", "src/main.rs"), "E_SUPPLY_CHAIN_PR_BOUNDARY", None),
        "request, way up": (None, pr("gene/a.b", "genes/a.b/../../x"), "E_SUPPLY_CHAIN_PATH_TRAVERSAL", None),
        "request, no files": (None, pr("gene/a.b"), "E_SUPPLY_CHAIN_PR_EMPTY", None),
        "request, no name": (None, pr(""), "E_SUPPLY_CHAIN_PR_EMPTY", None),
        "request, no name, way up": (None, pr("", "../x"), "E_SUPPLY_CHAIN_PATH_TRAVERSAL", None),
    }


def forge(population):
    text = population["signatures"][0]["signature_hex"]
    population["signatures"][0]["signature_hex"] = ("1" if text[0] == "0" else "0") + text[1:]


POPULATIONS = {  # name: (fault, expected code or None)
    "as signed": (None, None),
    "a number changed": (edit(PEOPLE, lambda p: p.update(epoch=p["epoch"] + 96)), "E_SUPPLY_CHAIN_TAMPERED_MANIFEST"),
    "a forged signature": (edit(PEOPLE, forge), "E_CRYPTO_BAD_SIGNATURE"),
}
READERS = {
    "score": ["--receipts", "evolution/epochs/epoch-002/receipts", "--out", "made.json"],
    "recombine": ["--min-win-prob", "0.01", "--out", "made.json"],
    "status": [],
}


def main():
    ask = argparse.ArgumentParser()
    ask.add_argument("baifai", type=pathlib.Path), ask.add_argument("compiler", type=pathlib.Path)
    ask.add_argument("--rust", type=pathlib.Path), ask.add_argument("--only", default="")
    args = ask.parse_args()
    compiler = args.compiler.resolve()
    env = {**os.environ, "BAIFAI_COMPILER": str(compiler)}
    (ROOT / "target/zero").mkdir(parents=True, exist_ok=True)
    wrong = done = 0
    with tempfile.TemporaryDirectory(dir=ROOT / "target/zero") as work:
        work = pathlib.Path(work)
        clean = {name: work / name for name in ("free", "rust")}
        packed = subprocess.run(["git", "archive", "HEAD", *PARTS], cwd=ROOT, stdout=subprocess.PIPE)
        if packed.returncode:  # no Rust any more
            packed = subprocess.run(["git", "archive", "HEAD", *(p for p in PARTS if (ROOT / p).exists())], cwd=ROOT, stdout=subprocess.PIPE, check=True)
        for name, place in clean.items():
            with tarfile.open(fileobj=io.BytesIO(packed.stdout)) as tar:
                for item in tar:
                    if item.isfile() and (name == "rust" or not RUST_FILE.search(item.name)):
                        put(item.name, tar.extractfile(item).read())(place)
            edit("evolution/meta_manifest.json", lambda m: m.update(compiler_sha256=hashlib.sha256(compiler.read_bytes()).hexdigest()))(place)
        built = {}
        for i, text in enumerate((FAILS, REFUTED)):
            (work / f"{i}.bfc").write_text(text)
            made = zero.run([str(args.baifai.resolve()), "self-build", f"{i}.bfc", f"{i}.bf", "--compiler", str(compiler), "--json"], 60, cwd=work, env=env)
            assert made[0] == 0, made
            built[text] = (work / f"{i}.bf").read_bytes()
        payload = min((clean["free"] / "genes").glob("*/*.bf"))

        def judge(program, copy, fault, extra):
            place = work / "case"
            shutil.copytree(clean[copy], place)
            try:
                if fault:
                    fault(place)
                code, out, err, _ = zero.run([str(program.resolve()), "evolve", "quarantine", "--root=" + str(place), "--json", *extra], 120, env=env)
            finally:
                (place / RECEIPT).parent.chmod(0o755) if (place / RECEIPT).parent.exists() else None
                shutil.rmtree(place)
            try:
                reply = json.loads(out)
            except ValueError:
                return code, [repr((out + err)[:200])], {}
            return code, [d["code"] for d in reply["diagnostics"]], reply

        for name, (fault, extra, expected, differs) in cases(built, payload.parent.name, str(payload.relative_to(clean["free"]))).items():
            if args.only not in name:
                continue
            done += 1
            code, codes, reply = judge(args.baifai, "free", fault, extra)
            bad = (code, codes) != ((1, [expected]) if expected else (0, []))
            if not expected and not bad:  # a check that looked at nothing must not count as passed
                bad = reply["verified_epoch_receipts"] != 5 or len(reply["replayed_golden_modules"]) != 6
            note = ""
            if args.rust and not differs:
                other = judge(args.rust, "rust", fault, extra)
                note = f"  Rust: {other[0]} {other[1]}"
                bad |= (other[0] == 0) != (code == 0)
            wrong += bad
            print("WRONG" if bad else "ok   ", f"{name}: {code} {codes}, expected {expected}{note}", flush=True)
        for name, (fault, expected) in POPULATIONS.items():
            for command, extra in READERS.items():
                if args.only not in f"{command}, {name}":
                    continue
                done += 1
                got = []
                for program, copy in ((args.baifai, "free"), (args.rust, "rust")):
                    if program:
                        place = work / "case"
                        shutil.copytree(clean[copy], place)
                        if fault:
                            fault(place)
                        code, out, err, _ = zero.run([str(program.resolve()), "evolve", command, "--json", *extra], 120, cwd=place, env=env)
                        try:
                            reply = json.loads(out)
                        except ValueError:
                            reply = {"diagnostics": [{"code": repr((out + err)[:200])}]}
                        if command == "status":  # it answers without a population that it can't trust
                            got.append((code, reply.get("population") is not None))
                        else:
                            got.append((code, [d["code"] for d in reply.get("diagnostics", [])], (place / "made.json").exists()))
                        shutil.rmtree(place)
                want = (0, expected is None) if command == "status" else (1, [expected], False) if expected else (0, [], True)
                bad = any(g != want for g in got[:1]) or any((g[0], g[-1]) != (want[0], want[-1]) for g in got[1:])
                wrong += bad
                print("WRONG" if bad else "ok   ", f"{command}, {name}: {', Rust: '.join(map(str, got))}, expected {want}", flush=True)
    print(f"{done} cases, {wrong} wrong")
    return 1 if wrong or not done else 0


if __name__ == "__main__":
    sys.exit(main())
