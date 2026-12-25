"""Replay the reviewed proof-generating pilot with one common Lean oracle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

from selectors_ir import SPECS, baifai_ir, rattle, require

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "target/bench/verified"
HOST = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
RATTLE = "3237c1496bb7566637d2bacf51c67d8c984d4e56"
LEAN = "leanprover/lean4:v4.37.1"
MESSAGES = json.loads((HERE / "messages.json").read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n")
    return digest(path.read_bytes())


def baifai(source, directory, task):
    bfc = directory / "answer.bfc"
    bfc.write_text("!bf2 verified\n" + source + "\n")
    env = dict(os.environ, BAIFAI_COMPILER=str(GUEST))
    data = subprocess.check_output([HOST, "build-total", bfc, "answer.bf", "--no-cache", "--json"],
                                   cwd=directory, env=env)
    (directory / "build.json").write_bytes(data)
    build = json.loads(data)
    require(build["success"] and build["total_proven"] and build["guest"]["cross_checked"]
            and build["guest"]["compiler_sha256"] == digest(GUEST.read_bytes()), "guest required")
    module = json.loads(subprocess.check_output(
        [HOST, "inspect", "answer.bf", "--source", "--no-cache"], cwd=directory))
    return baifai_ir(module, task)


# Only the exact reviewed lines are accepted. A response cannot append a
# declaration, change the proposition or install additional Lean axioms.
TACTICS = {
    "split <;> omega",
    "split <;> [exact (Nat.max_eq_right (by omega)).symm; exact (Nat.max_eq_left (by omega)).symm]",
    "split <;> [exact (Nat.min_eq_left (by omega)).symm; exact (Nat.min_eq_right (by omega)).symm]",
    "simp only [Nat.min_def, Nat.max_def]; repeat' split; all_goals omega",
    "simp only [Nat.min_def, Nat.max_def]; (repeat' split) <;> omega",
    "split <;> split <;> first | omega | (split <;> omega)",
}


def check_proof(directory, task, branches, attempt, index):
    argc, specs = SPECS[task]
    proofs = attempt.splitlines()
    require(len(proofs) == len(specs) == len(branches) and set(proofs) <= TACTICS, "unreviewed tactic")
    params = "xyz"[:argc]
    args = "(" + " ".join(params) + " : Nat) " + " ".join(f"(_h{v} : {v} < 256)" for v in params)
    lines = ["import Std"]
    for (name, spec), expr, proof in zip(specs.items(), branches, proofs):
        lines.extend([f"theorem {name} {args} : {expr} = {spec} := by", "  " + proof,
                      "#print axioms " + name])
    file = directory / f"Proof{index}.lean"
    file.write_text("\n".join(lines) + "\n")
    proc = subprocess.run(["lean", "+" + LEAN, file.name], cwd=directory,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60)
    file.with_suffix(".log").write_text(proc.stdout)
    if proc.returncode:
        require(proc.returncode == 1 and "error:" in proc.stdout, proc.stdout)
        return False
    for name in specs:
        require(f"'{name}' depends on axioms:" in proc.stdout and "sorryAx" not in proc.stdout,
                "missing Lean theorem")
    return True


def official_rattle(directory, checkout):
    """Extra gate on a prepared host. No unproved build mode or cached user flags."""
    root = checkout.resolve()
    require(platform.system() == "Linux" and platform.machine() == "x86_64"
            and "avx2" in Path("/proc/cpuinfo").read_text().split(), "requires x86-64 Linux AVX2")
    require(subprocess.check_output(["git", "-C", root, "rev-parse", "HEAD"],
                                    text=True).strip() == RATTLE, "wrong Rattle revision")
    require(not subprocess.check_output(["git", "-C", root, "status", "--porcelain",
                                          "--untracked-files=no"]), "modified Rattle checkout")
    (directory / "MODULE.bazel").write_text(
        'bazel_dep(name = "rattle")\nlocal_path_override(module_name = "rattle", path = '
        + json.dumps(str(root / "rattle")) + ')\n')
    (directory / ".bazelversion").write_bytes((root / "rattle/.bazelversion").read_bytes())
    (directory / "BUILD.bazel").write_text('load("@rattle//bazel:rules.bzl", "rattle_library")\n'
                                            'rattle_library(name = "selectors")\n')
    with (directory / "bazel.log").open("w") as log:
        subprocess.run(["bazel", "--ignore_all_rc_files", "build", "//:selectors"],
                       cwd=directory, check=True, stdout=log, stderr=subprocess.STDOUT)


def grade(task, arm, messages):
    directory = OUT / task / arm
    directory.mkdir(parents=True, exist_ok=True)
    source = messages[0]["answer"]
    if arm == "rattle":
        (directory / "src").mkdir(exist_ok=True)
        (directory / "src/lib.rt").write_text(source + "\n")
        branches = rattle(source, task)
    else:
        branches = baifai(source, directory, task)
    attempts = [check_proof(directory, task, branches, msg["answer"], i)
                for i, msg in enumerate(messages[1:], 1)]
    if arm == "baifai":
        error = "unexpected token '['" if task == "byte-extrema" else "unsolved goals"
        require(error in (directory / "Proof1.log").read_text(),
                "original diagnostic changed")
    return attempts


def meter(messages, encode):
    history, turns = 0, []
    for msg in messages:
        inp = history + len(encode(msg["prompt"]))
        out = len(encode(msg["answer"]))
        turns.append(dict(phase=msg["phase"], input_tokens=inp, output_tokens=out))
        history = inp + out
    return turns


def score(encoding, outcomes, gate):
    official = gate is not None
    import tiktoken
    encode = tiktoken.get_encoding(encoding).encode_ordinary
    folder = OUT / ("official" if official else "shared") / encoding
    folder.mkdir(parents=True, exist_ok=True)
    controls = [digest(Path(__file__).read_bytes()), digest((HERE / "selectors_ir.py").read_bytes()),
                MESSAGES, LEAN, tiktoken.__version__, official]
    plan = dict(version=2, meter="visible_text", model="session-default-unpinned",
                tokenizer=encoding, context="fresh", seeds=[0], tasks=list(SPECS),
                budget_tokens=4096, controls_sha256=digest(json.dumps(controls).encode()),
                arms=[dict(id="baifai", revision=digest(GUEST.read_bytes())),
                      dict(id="rattle", revision=RATTLE)])
    plan_hash = dump(folder / "plan.json", plan)
    rows = []
    for task, cohort in MESSAGES.items():
        for arm, messages in cohort.items():
            status = "verified" if outcomes[task][arm][-1] else "failed"
            if official and arm == "rattle" and gate[task] != "verified":
                status = gate[task]
            d = OUT / task / arm
            proofs = [digest((d / f"Proof{i}.lean").read_bytes()) for i in range(1, len(messages))]
            evidence = dict(arm=arm, task=task, plan=plan_hash, attempts=outcomes[task][arm],
                            messages=messages, lean=LEAN, proof_files=proofs, outcome=status,
                            rattle_bazel=gate[task] if arm == "rattle" and official else None)
            evidence_hash = dump(folder / f"{task}-{arm}.json", evidence)
            rows.append(dict(plan_sha256=plan_hash, arm=arm, seed=0, task=task,
                             outcome=status,
                             turns=meter(messages, encode), evidence_sha256=evidence_hash))
    dump(folder / "results.json", rows)
    data = subprocess.check_output([HOST, "evolve", "compare", "plan.json", "results.json",
                                    "--json", "--pretty"], cwd=folder)
    (folder / "report.json").write_bytes(data)
    return json.loads(data)["arms"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rattle-checkout", type=Path, help="require official Bazel proof build too")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    outcomes = {task: {arm: grade(task, arm, msgs)
                       for arm, msgs in cohort.items()} for task, cohort in MESSAGES.items()}
    gate = None
    if args.rattle_checkout:
        gate = {}
        for task in MESSAGES:
            directory = OUT / task / "rattle"
            try:
                official_rattle(directory, args.rattle_checkout)
                gate[task] = "verified"
            except (OSError, ValueError, subprocess.CalledProcessError) as e:
                # Never lose a trial or count a shared proof as a Bazel success.
                gate[task] = ("failed" if isinstance(e, subprocess.CalledProcessError)
                              and e.cmd[0] == "bazel" else "unavailable")
                (directory / "gate-error.txt").write_text(str(e) + "\n")
                print(f"{task} Rattle build {gate[task]}: {e}")
    result = dict(scope="Lean proofs of byte selectors", lean=LEAN, proof_attempts=outcomes,
                  rattle_bazel=gate or "not run",
                  official_rattle_tokens_per_verified_task=None, meter="visible_text")
    if not args.check_only:
        os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))
        result["scores"] = {name: score(name, outcomes, gate)
                            for name in ("o200k_base", "cl100k_base")}
        if args.rattle_checkout:
            result["official_rattle_tokens_per_verified_task"] = {
                name: stats["rattle"]["verification"]["tokens_per_verified_task"]
                for name, stats in result["scores"].items()}
        dump(OUT / ("official.json" if args.rattle_checkout else "shared.json"), result)
    print(json.dumps(result, indent=2))
    require(not gate or all(x == "verified" for x in gate.values()), "official Rattle gate incomplete")
    require(outcomes == {task: {"baifai": [False, True], "rattle": [True]} for task in SPECS},
            "unexpected proof results")


if __name__ == "__main__":
    main()
