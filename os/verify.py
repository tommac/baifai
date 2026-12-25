"""Verify guest OS behavior, link the local feedback to its exact build and check native emission."""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "bench/os"))
from oracle import cases
from pi3.backend import lower
from pi3.runtime import check_image

CLI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
OUT = ROOT / "target/os"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*args, cwd=OUT):
    r = subprocess.run([CLI, *args, "--json"], cwd=cwd, text=True, stdout=subprocess.PIPE,
                       env=dict(os.environ, BAIFAI_COMPILER=str(GUEST)), timeout=180)
    if r.returncode:
        raise RuntimeError(r.stdout[:2500])
    return json.loads(r.stdout)


def check_target():
    # These entrypoints are called by assembly. Check their arities even if
    # no other guest function references them.
    src = json.loads((OUT / "kernel.json").read_text())
    abi = {"emit": 2, "initial": 0, "demo": 2, "trial": 2, "step": 4, "receive": 3,
           "pending": 2, "journal": 3, "transmit": 2}
    functions = {d["bind"]: d for d in src["declarations"]}
    for name, arity in abi.items():
        require(functions[name]["in"] == ["i64"] * arity, f"board ABI: {name}")
    asm, offsets = lower(src)
    require(asm == (OUT / "kernel.S").read_text() and
            offsets == json.loads((OUT / "offsets.json").read_text()), "lowering mismatch")
    # Fixed negative fixtures exercise the native boundary even for a valid build.
    bad = [
        {"eff": ["io"]}, {"bind": "not-a-symbol"}, {"in": ["i64"] * 5},
        {"out": "bytes"}, {"post": {}},
    ]
    for inst in (["call", "@probe"], ["call", "@missing"], ["div", 2, 0],
                 ["wadd", "%0", 1], ["wadd", 1 << 63, 0], ["sel", 1, 2, 3]):
        bad.append({"body": {"b": [{"p": [], "i": [[0, *inst]], "t": ["ret", "%0"]}]}})
    for variant in bad:
        fn = dict(bind="probe", k="fn", eff=[], out="i64",
                  body={"b": [{"p": [], "i": [], "t": ["ret", 0]}]})
        fn["in"] = []
        fn.update(variant)
        try:
            lower(dict(ir_version=2, declarations=[fn]))
        except ValueError:
            continue
        raise ValueError(f"backend accepted {variant}")
    return len(bad)


def test_vm(native):
    tests = defaultdict(list)
    for fn, args in cases():
        call = " ".join(map(str, args))
        tests[fn.__name__].append(f"(assert (== (@{fn.__name__} {call}) {fn(*args)}))")
    if native:
        # Derive reference and input from the actual linked bytes, including BL relocations.
        image = (OUT / "kernel8.img").read_bytes()
        symbols = {p[-1]: int(p[0], 16)-0x80000 for line in (OUT / "kernel.map").read_text().splitlines()
                   if len(p := line.split()) == 5 and p[0] != "VMA"}
        code = image[symbols["kernel_begin"]:symbols["kernel_end"]]
        ops = image[symbols["ops_begin"]:symbols["ops_end"]]
        require(code and len(code) == len(ops) and len(code) % 4 == 0, "bad kernel or op section")
        for i in range(0, len(code), 4):
            op = struct.unpack_from("<I", ops, i)[0]
            want = struct.unpack_from("<I", code, i)[0]
            tests[f"word_{i//1024}"].append(f"(assert (== (@emit {op} {i//4}) {want}))")
        tests["unknown"].append("(assert (== (@emit 0 0) 0))")
    source = (ROOT / "os/kernel.bfc").read_text() + (ROOT / "os/pi3/emitter.bfc").read_text()
    if native:
        require(source == (OUT / "kernel.bfc").read_text(), "kernel changed during build")
    fixtures = (ROOT / "os/tests.bfc").read_text()
    source += fixtures
    for name, checks in tests.items():
        source += f"\ntest check_{name}:(do {' '.join(checks)})\n"
    # Isolate evaluator instructions from the build's recorded session.
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        Path(work, "test.bfc").write_text(source)
        build = run("self-build", "test.bfc", "test.bf", "--compiler", GUEST, "--cross-check", cwd=work)
        result = run("run", "test.bf", "--no-cache", "--max-steps", "10000000", cwd=work)
        require(build["cross_checked"] and build["compiler_sha256"] == digest(GUEST)
                and result["success"] and {t["name"] for t in result["tests"]} ==
                {"lifecycle", "stale_or_torn", "serial", *("check_"+name for name in tests)} and
                all(t["status"] == "passed" for t in result["tests"]), "guest regression failed")
    return dict(assertions=sum(map(len, tests.values())), fixture_assertions=fixtures.count("(assert "), lifecycle=True,
                native_words=len(code)//4 if native else None, test_program=build["program_id"])


def feedback():
    proof = json.loads((OUT / "proof.json").read_text())
    strain = json.loads((OUT / "strain.json").read_text())
    core = json.loads((OUT / "kernel.json").read_text())
    functions = {d["bind"]: d for d in core["declarations"]}
    require(strain["signature_verified"] and proof["total_proven"] and proof["guest"]["cross_checked"]
            and proof["guest"]["compiler_sha256"] == digest(GUEST)
            and proof["guest"]["program_id"] == proof["program_id"]
            and len(proof["verification"]) == len(functions)
            and all(v["certificate"]["status"] == "proven" for v in proof["verification"]),
            "missing strain, guest, or proof evidence")
    items = json.loads((ROOT / "evolution/os_feedback.json").read_text())
    proposals = []
    for item in items:
        node = item["node"]
        count = len(functions[node]["body"]["b"][0]["i"])
        witness = dict(current_inst_count=count, proposed_gene_name=item["name"],
                       projected_inst_count=item["projected_instructions"],
                       proposed_signature={k: item[k] for k in ["operation", "observation", "acceptance"]})
        proposals.append(dict(category=item["category"], node_id=node, witness=witness))
    first = proposals[0]
    receipt = run("evolve", "report", "kernel.bf", "--genes-dir", ROOT / "genes",
                  "--submitter", "pi3-build", "--fit", "minor-friction",
                  "--friction-category", first["category"], "--friction-node", first["node_id"],
                  "--counterfactual", json.dumps(first["witness"]),
                  "--additional-proposals", json.dumps(proposals[1:]), "--out", "draft.json")
    usage = receipt["usage_proof"]
    require(usage["final_program_id"] == proof["program_id"] and not usage["verified_refuted_nodes"]
            and receipt["strain_id"] == strain["champion_strain_id"], "receipt mismatch")
    clusters = run("evolve", "cluster", "--receipts", "draft.json", "--genes-dir", ROOT / "genes")
    require({c["proposed_gene_name"] for c in clusters["backlog"]} == {i["name"] for i in items},
            "missing evolution feedback")
    (OUT / "local-backlog.json").write_text(json.dumps(clusters, indent=2) + "\n")
    return dict(strict_proven=len(functions), receipt_verification=usage, receipt=receipt["receipt_id"],
                proposals=len(items), population=strain["manifest_sha256"])


def main():
    args = argparse.ArgumentParser()
    args.add_argument("--image", action="store_true")
    native = args.parse_args().image
    OUT.mkdir(exist_ok=True, parents=True)
    report = test_vm(native)
    if native:
        report["runtime"] = check_image((OUT / "kernel.elf").read_bytes(), (OUT / "kernel8.img").read_bytes(),
                                        json.loads((OUT / "translation.json").read_text()))
        inputs = ("os/pi3/runtime.py", "os/pi3/backend.py", "os/pi3/image.sh", "os/kernel.bfc", "os/tests.bfc", "os/pi3/emitter.bfc", "os/pi3/boot.S",
                  "os/pi3/layout.ld", "experiments/pi3/uart.inc", "experiments/pi3/config.txt")
        report.update(feedback(), rejected_native_fixtures=check_target(), image_sha256=digest(OUT / "kernel8.img"),
                      guest_sha256=digest(GUEST), inputs={name: digest(ROOT / name) for name in inputs})
        (OUT / "build.json").write_text(json.dumps(report, indent=2) + "\n")
        path = OUT.parent / "baifai-os-pi3.zip"
        # Fix order, timestamp, permissions and storage so independent builds
        # of the same files agree even across time zones and zlib versions.
        members = [OUT / name for name in ("kernel8.img", "config.txt", "build.json",
                                            "local-backlog.json", "draft.json", "proof.json")]
        members.extend([ROOT / "os/README.md", ROOT / "LICENSE"])
        with ZipFile(path.with_suffix(".tmp"), "w") as bundle:
            for member in members:
                entry = ZipInfo(member.name)
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                bundle.writestr(entry, member.read_bytes())
        path.with_suffix(".tmp").replace(path)
    print(json.dumps(report))


if __name__ == "__main__":
    main()
