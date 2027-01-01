#!/usr/bin/env python3
"""The stored proof controls, evolution/proof_controls.json, judged by every command that is named.

    python3 -B tests/controls.py COMMAND...

Programs that trap or claim something untrue must be refused for the reason that is stored, and sound ones must be proven. `make rebuild` asks the
Rust command alone, but a false proof in either verifier is one too many. The first command is ours. The others are older and no longer change: a sound
program marked "newer" needs a rule that they don't have, so they must leave it unproven, without an input that breaks it. A test harness, not part of the product.
"""
import concurrent.futures as cf, json, os, pathlib, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV = {**os.environ, "BAIFAI_COMPILER": os.environ.get("BAIFAI_COMPILER") or str(ROOT / "target/baifai/rebuilt.bf")}


def wrong(folder, command, sound, case, older=False):
    """What the command says about one control, if it isn't what it must say."""
    with tempfile.TemporaryDirectory(dir=folder) as here:
        pathlib.Path(here, "c.bfc").write_text("!bf2 control\n" + case["source"] + "\n")
        guards = [f"--guard={effect}={node}" for effect, node in case.get("guard", {}).items()]
        done = subprocess.run([os.path.abspath(command), "build-total", "c.bfc", "c.bf", "--no-cache", "--json", *guards], cwd=here, env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        try: said = json.loads(done.stdout)
        except ValueError: return f"exit {done.returncode}: {(done.stdout + done.stderr)[:300]}"
        found = said.get("diagnostics") or []; short = [(d["code"], d["message"][:160]) for d in found[:3]]
        if sound and older and case.get("newer"): return None if found and {d["code"] for d in found} <= {"E_TOTAL_UNPROVEN", "E_TOTAL_UNPROVEN_EFFECT_FN"} else f"marked as newer, but the older command doesn't just leave it unproven: {short}"
        if sound: return None if said.get("total_proven") and pathlib.Path(here, "c.bf").exists() else f"a sound program is refused: {short}"
        if not found or pathlib.Path(here, "c.bf").exists(): return "ACCEPTED, and it must be refused"
        if found[0]["code"] not in case["expect"]: return f"refused for another reason than {case['expect']}: {short}"
        # The samples that follow every proof can hide a false one. It is still false.
        return "a false proof that only the samples caught" if any("overruled_proof" in (d.get("details") or {}) for d in found) else None


def main():
    commands, controls = sys.argv[1:], json.loads((ROOT / "evolution/proof_controls.json").read_text())
    if not commands: sys.exit(__doc__)
    jobs = [(command, kind == "accept", case, command != commands[0]) for command in commands for kind in ("refuse", "accept") for case in controls[kind]]
    with tempfile.TemporaryDirectory() as folder, cf.ThreadPoolExecutor(8) as pool: answers = list(pool.map(lambda job: wrong(folder, *job), jobs))
    bad = [(command, case["name"], answer) for (command, _, case, _), answer in zip(jobs, answers) if answer]
    print(f"{len(jobs)} judged: {len(controls['refuse'])} to refuse and {len(controls['accept'])} to prove, by {len(commands)} command(s). {len(bad)} wrong")
    for command, name, answer in bad: print(f"  {name}, by {command}: {answer}")
    sys.exit(bool(bad or not controls["refuse"] or not controls["accept"]))


if __name__ == "__main__": main()
