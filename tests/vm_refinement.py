"""Fresh guest, VM and kernel replay. No receipt is accepted as an input."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import guarantee_loaded
import vm_arithmetic
import vm_collections
import vm_invocation
import vm_loader
import vm_post
import vm_registers
import vm_transition
from guarantees import digest, require

HERE = Path(__file__).resolve().parent
CHAIN = HERE / "vm_loader_chain.lean"
THEOREMS = ["Chain.loadedTarget", "Chain.loadedChecker", "Chain.loadedAdmission", "Chain.depleted"]


def compose(root, source, name, expected):
    out = root / (name + ".lean")
    out.write_bytes(source.read_bytes())
    before = digest(out)
    p = subprocess.run(["lean", "+" + guarantee_loaded.VERSION, "-j1", "-R", root,
                        "-o", out.with_suffix(".olean"), out], cwd=root,
                       env=dict(os.environ, LEAN_PATH=str(root)), timeout=180,
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    require(p.returncode == 0 and "sorry" not in p.stdout and before == digest(out) == digest(source),
            (name, p.stdout[:1600]))
    proofs = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        p.stdout, re.M)
    require([n for n, _ in proofs] == expected and
            all(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}
                for _, deps in proofs), p.stdout)
    return dict(axioms=dict(proofs), sha256=before)


def test(cli, guest, model, prover):
    paths = [cli, guest, HERE.parent / "toolchain/vm_host.bfc", Path(guarantee_loaded.__file__)]
    paths.extend(sorted(f for f in HERE.glob("vm_*") if f.suffix in {".bfc", ".lean", ".py"}))
    before = list(map(digest, paths))
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        report = guarantee_loaded.exercise(cli, guest, model, root)
        image = report["vm"]["original_sha256"]
        require(image == vm_invocation.IMAGE and before[:2] ==
                [report["cli_sha256"], report["compiler_sha256"]], "wrong loaded evidence")
        rows = dict(loaded=report)
        for name, step in [("loader", vm_loader), ("control", vm_transition),
                           ("post", vm_post), ("invocation", vm_invocation)]:
            rows[name] = step.check(cli, guest, root, report)
        rows["chain"] = compose(root, CHAIN, "VMLoaderChain", THEOREMS)
        rows["execution"] = compose(root, HERE / "vm_execution.lean", "VMExecution",
                                    ["Execution." + n for n in ("captured", "targetState", "checkerState",
                                     "targetResult", "checkerResult",
                                     "exactAdmission", "admittedExecution", "controls")])
        rows["registers"] = vm_registers.check(cli, guest, prover, root, report)
        rows["arithmetic"] = vm_arithmetic.test(cli, guest, prover)
        rows["collections"] = vm_collections.test(cli, guest)
        require(all(rows[k]["vm_sha256"] == image for k in
                    ("control", "post", "invocation", "registers", "arithmetic", "collections"))
                and before == list(map(digest, paths)) and digest(root / "vm.bf") == image,
                "evidence from different inputs")
        return dict(compiler_sha256=before[1], cli_sha256=before[0], vm_sha256=image,
                    sources={p.name: h for p, h in zip(paths[2:], before[2:])}, checks=rows,
                    complete_vm_refinement="unproven", native_refinement="unproven",
                    compiler_self_proof="unproven")



def tail(cli, guest, model, prover, profile=guarantee_loaded.VM_232):
    """Run only the selected tail interpreter projections on the same interpreter."""
    import vm_tail_post

    source = HERE.parent / "toolchain/vm_host.bfc"
    paths = [cli, guest, source, Path(guarantee_loaded.__file__)]
    paths.extend(sorted(f for f in HERE.glob("vm_*") if f.suffix in {".bfc", ".lean", ".py"}))
    paths.extend([HERE / "relay_execution.py", HERE / "relay_execution.lean"])
    paths.extend(sorted(f for f in HERE.glob("tail_*") if f.suffix in {".bfc", ".lean", ".py"}))
    before = list(map(digest, paths))
    require(before[2] == profile["source"], "wrong VM for tail-call proofs")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        loaded = guarantee_loaded.exercise(cli, guest, model, root, vm_232=source)
        rows = dict(loader=vm_loader.check(cli, guest, root, loaded, vm_232=source),
                    returns=vm_tail_post.test(cli, guest, source),
                    arithmetic=vm_arithmetic.test(cli, guest, prover),
                    collections=vm_collections.test(cli, guest))
        require(all(r["vm_sha256"] == profile["original"] for r in rows.values())
                and loaded["vm"]["original_sha256"] == profile["original"] == digest(root / "vm.bf")
                and before[:2] == [loaded["cli_sha256"], loaded["compiler_sha256"]]
                and before == list(map(digest, paths)), "tail-call proofs use different inputs")
        return dict(compiler_sha256=before[1], cli_sha256=before[0], vm_sha256=profile["original"],
                    sources={p.name: h for p, h in zip(paths[2:], before[2:])}, checks=dict(loaded=loaded, **rows),
                    invocation_refinement="unproven", full_tail_transfer="unproven",
                    complete_vm_refinement="unproven", native_refinement="unproven",
                    compiler_self_proof="unproven")


if __name__ == "__main__":
    version = len(sys.argv) == 6 and sys.argv[5] in guarantee_loaded.TAIL_PROFILES
    require(version or len(sys.argv) == 5, "expected CLI COMPILER MODEL PROVER [--vm-2.3.2|--vm-node]")
    args = [Path(p).resolve() for p in sys.argv[1:5]]
    print(json.dumps(tail(*args, guarantee_loaded.TAIL_PROFILES[sys.argv[5]]) if version else test(*args), sort_keys=True))
