"""What evolution/promote.bfc signs and what it refuses, with a throwaway key and a stand-in for evolution/gate.py, in a copy of the ledger.

python3 -B tests/promote.py FOLDER NATIVE RUNTIME      FOLDER has the command and its linked parts (target/cli/2)"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PARTS, NATIVE, RUNTIME = (Path(p).resolve() for p in sys.argv[1:4])
CLI = PARTS / "baifai"
RECEIPTS = ROOT / "evolution/epochs/epoch-002/receipts"
LOCK = (ROOT / "evolution/prover.lock").read_text().strip()
KEY = ("--signing-key", "key.json")
STAND_IN = """import json, os, sys
m, mode = json.load(sys.stdin), open("mode").read()
open("seen", "w").write(json.dumps({"env": sorted(os.environ), "signatures": m["signatures"]}))
if mode == "fail": sys.exit(1)
print(json.dumps({"gate": {"eligible": mode != "no", "manifest_sha256": "0" * 64 if mode == "other" else m["manifest_sha256"], "rows": int(mode != "empty"),
                           "regions": 2}, "prover_revision": "0" * 40 if mode == "prover" else open("evolution/prover.lock").read().strip()}))
"""
wrong = []


def expect(label, got, want):
    if got != want:
        wrong.append(label)
        print(f"WRONG {label}: {got} instead of {want}")


with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
    work, tree = Path(temp), Path(temp) / "tree"
    (tree / "evolution").mkdir(parents=True)
    shutil.copytree(ROOT / "genes", tree / "genes")
    for name in ("population.json", "prover.lock"):
        shutil.copy(ROOT / "evolution" / name, tree / "evolution" / name)
    gate = tree / "evolution/gate.py"
    gate.write_text(STAND_IN)
    before = (tree / "evolution/population.json").read_bytes()
    os.symlink(PARTS / "driver.bf", work / "driver.bf")
    text = (ROOT / "evolution/promote.bfc").read_text()
    (work / "promote.bfc").write_text(text.replace("@GATE@", hashlib.sha256(gate.read_bytes()).hexdigest()).replace("@PROVER@", LOCK))
    built = json.loads(subprocess.run([CLI, "self-build", work / "promote.bfc", work / "promote.bf", "--json"], check=True,
                                      capture_output=True, text=True).stdout)
    # promote.bfc links the whole command with `!use "driver.bf" *`, so a function of its own silently stands for one of the
    # driver's with the same name. Only cli_main may: the build says which ones it replaced.
    expect("what promote.bfc replaces in the command", built.get("replaced"), ["cli_main"])
    subprocess.run([NATIVE, "--allow", "fs.read,files,proc", work / "promote.bf", RUNTIME, work / "promote"], check=True)
    os.chmod(work / "promote", 0o755)

    def run(*args, mode="ok", command=False):
        (tree / "mode").write_text(mode)
        words = [CLI, "evolve", *args, "--json"] if command else [work / "promote", *args]
        done = subprocess.run(words, cwd=tree, capture_output=True, text=True, env={**os.environ, "BAIFAI_ROOT_KEY_JSON": "x", "GH_TOKEN": "x"})
        try:
            reply = json.loads(done.stdout)
        except ValueError:
            reply = {}
        return done.returncode, reply["diagnostics"][0]["code"] if reply.get("diagnostics") else None, reply

    def result(name, *args, **how):
        """How it ended, and the file that it wrote, if any."""
        out = tree / f"out-{len(list(tree.iterdir()))}.json"
        code, why, _ = run(name, *args, "--out", out.name, **how)
        return code, why, json.loads(out.read_text()) if out.exists() else None

    def change(name, population, *args, **how):
        extra = ("--receipts", RECEIPTS) if name == "score" else ("--min-win-prob", "0.01")
        return result(name, *extra, "--population", population, *args, **how)

    expect("a new key", run("keygen", "--out", "key.json", command=True)[0], 0)
    expect("a key that is no root", result("sign-manifest", *KEY), (1, "E_SUPPLY_CHAIN_UNTRUSTED_SIGNER", None))
    code, _, good = result("sign-manifest", *KEY, "--register-trusted-root")
    expect("a key that becomes a root", (code, len(good["signatures"])), (0, 1))
    seen = json.loads((tree / "seen").read_text())
    expect("the checks see neither key nor token", [k for k in ("BAIFAI_ROOT_KEY_JSON", "GH_TOKEN") if k in seen["env"]], [])
    expect("the checks see no signature", seen["signatures"], [])

    signature = good["signatures"][0]
    field = next(k for k in signature if len(signature[k]) == 128)
    flipped = {**signature, field: "01"[signature[field][0] == "0"] + signature[field][1:]}
    for name, new in (("good", {}), ("forged", {"signatures": [flipped]}), ("altered", {"epoch": 99}), ("unsigned", {"signatures": []})):
        (tree / f"{name}.json").write_text(json.dumps({**good, **new}))
    expect("its signature holds", run("verify-manifest", "--population", "good.json", command=True)[0], 0)
    for name in ("score", "recombine"):
        for mode in ("fail", "no", "other", "empty", "prover"):
            expect(f"{name}, checks: {mode}", change(name, "good.json", *KEY, mode=mode), (1, "E_EVOLUTION_GATE", None))
        for population in ("good", "unsigned"):
            preview = change(name, f"{population}.json", command=True)
            made = change(name, f"{population}.json", *KEY)
            expect(f"{name} of {population}", (made[0], preview[0], len(made[2]["signatures"]), len(preview[2]["signatures"])), (0, 0, 1, 0))
            expect(f"{name} of {population} signs what the preview showed", {**made[2], "signatures": []}, preview[2])
            (tree / "made.json").write_text(json.dumps(made[2]))
            expect(f"{name} of {population} holds", run("verify-manifest", "--population", "made.json", command=True)[0], 0)
        for population, code in (("forged", "E_CRYPTO_BAD_SIGNATURE"), ("altered", "E_SUPPLY_CHAIN_TAMPERED_MANIFEST")):
            expect(f"{name} of {population}", change(name, f"{population}.json", *KEY), (1, code, None))
            expect(f"preview of {name} of {population}", change(name, f"{population}.json", command=True), (1, code, None))
    grown = json.loads(json.dumps(good))
    champion, strain = grown["champion_strain_id"], next(k for k, v in grown["strains"].items() if v["status"] == "active")
    grown["strains"][strain]["posterior"].update(alpha=400.0, beta=1.0, raw_trials=400, effective_trials=399.0, distinct_identities=50)
    (tree / "grown.json").write_text(json.dumps(grown))
    (tree / "grown.json").write_text(json.dumps(result("sign-manifest", *KEY, "--population", "grown.json")[2]))
    for command in (True, False):
        code, _, after = change("score", "grown.json", *(() if command else KEY), command=command)
        expect(f"the champion after score, {'preview' if command else 'signed'}",
               (code, after["champion_strain_id"], after["strains"][champion]["status"], after["strains"][strain]["status"]),
               (0, champion, "champion", "active") if command else (0, strain, "graduated", "champion"))
    for population in ("good", "forged", "altered", "unsigned"):
        shown = run("status", "--population", f"{population}.json", command=True)[2]["population"]
        expect(f"status of {population}", shown is not None, population in ("good", "unsigned"))
    for args in (("gate",), ("sign-manifest", *KEY), ("score", "--receipts", RECEIPTS, *KEY), ("score", "--receipts", RECEIPTS, "--auto-promote"), ("recombine", *KEY)):
        expect(f"the command itself, {args[0]}", run(*args, command=True)[:2], (1, "E_EVOLUTION_GATE"))
    for args in (("sign-manifest", "--signing-ky", "key.json"), ("score", "--signing-key"), ("gate", "x"), ()):
        expect(f"unknown words {args}", run(*args)[0], 2)
    gate.write_text(STAND_IN + "\n")
    expect("another gate.py than it was built with", run("gate")[:2], (1, "E_EVOLUTION_GATE"))
    expect("the ledger is as it was", (tree / "evolution/population.json").read_bytes() == before, True)

if wrong:
    sys.exit(f"{len(wrong)} of the answers of evolution/promote.bfc are wrong")
print("evolution/promote.bfc signs what passed the checks and nothing else")
