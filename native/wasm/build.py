#!/usr/bin/env python3
"""Lower a checked BAIFAI v2 module (.bf) to WebAssembly with the BAIFAI-written backend.

The backend (wasm_aot.bfc) is compiled by the BAIFAI guest compiler and executed on the
BAIFAI VM. This script only moves bytes: it embeds the input module as a byte literal in
a driver test, runs that test, and decodes the hex the guest program prints. It never
generates WebAssembly itself and fails if the guest build or run fails.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import resource
import subprocess

ROOT = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().with_name("wasm_aot.bfc")


def find_host() -> str:
    for cand in (os.environ.get("BAIFAI_BIN"), ROOT / "target/cli/baifai", ROOT / "target/release/baifai"):
        if cand and Path(cand).exists():
            return str(cand)
    raise FileNotFoundError("BAIFAI host runner not found (set BAIFAI_BIN)")


def find_guest() -> str:
    for cand in (os.environ.get("BAIFAI_COMPILER"), ROOT / "target/baifai/rebuilt.bf"):
        if cand and Path(cand).exists():
            return str(Path(cand).resolve())
    raise FileNotFoundError("BAIFAI guest compiler not found (set BAIFAI_COMPILER)")


def _deep_stack() -> None:
    # Guest loops are recursion on the VM; give the host the largest stack the OS allows.
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    want = hard if hard != resource.RLIM_INFINITY else 1 << 30
    try:
        resource.setrlimit(resource.RLIMIT_STACK, (want, hard))
    except (ValueError, OSError):
        pass


def run(cmd: list[str], env: dict[str, str]) -> dict:
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, preexec_fn=_deep_stack)
    if proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:4])} failed:\n{(proc.stdout or proc.stderr)[:4000]}")
    return json.loads(proc.stdout)


def compile_to_wasm(
    module: Path, out: Path, work: Path, drop_contracts: bool = False, allow_unsupported: bool = False,
    max_steps: int = 20_000_000_000,
) -> dict:
    # A refusal must not leave the code of an older module behind.
    if out.is_file() and out.read_bytes()[:4] == b"\0asm":
        out.unlink()
    host, guest = find_host(), find_guest()
    env = dict(os.environ, BAIFAI_COMPILER=guest)
    work.mkdir(parents=True, exist_ok=True)
    bf = module.read_bytes()
    driver = work / "wasm_driver.bfc"
    driver.write_text(
        BACKEND.read_text()
        + "\n; Generated driver: the input module travels as a byte literal.\n"
        + "test emit_wasm eff (io.out):\n"
        + f'  (match (@compile_bf_to_wasm b"{bf.hex()}" {"true" if drop_contracts else "false"})\n'
        + '    ((e) (emit (str_concat "ERR " e)))\n'
        + '    ((r) (do (emit (str_concat "UNSUPPORTED " (i64_to_str (.1 r)))) (emit (str_concat "DROPPED " (i64_to_str (.2 r)))) (emit (@hex (.0 r))))))\n'
    )
    driver_bf = work / "wasm_driver.bf"
    built = run([host, "--json", "assemble", str(driver), str(driver_bf), "--no-cache"], env)
    guest_info = built.get("guest", {})
    if not (built.get("success") and guest_info.get("success") and guest_info.get("cross_checked")):
        raise RuntimeError(f"guest build of the wasm backend failed: {json.dumps(built)[:2000]}")
    ran = run(
        [host, "--json", "run", str(driver_bf), "--allow-io", "--no-cache",
         "--max-steps", str(max_steps), "--max-depth", "1000000"],
        env,
    )
    tests = {t["name"]: t for t in ran.get("tests", [])}
    target = tests.get("emit_wasm")
    if not ran.get("success") or target is None or target.get("status") != "passed":
        raise RuntimeError(f"guest wasm backend run failed: {json.dumps(ran)[:2000]}")
    lines = [ln for ln in target.get("output", "").splitlines() if ln]
    if lines and lines[0].startswith("ERR E_CONTRACTS"):
        raise SystemExit(f"{lines[0][4:]}. Nothing was written. Pass --drop-contracts if every caller keeps them.")
    if not lines or lines[0].startswith("ERR "):
        raise RuntimeError(f"backend rejected the module: {lines[:1]}")
    unsupported, dropped = (int(line.split()[1]) for line in lines[:2])
    if unsupported and not allow_unsupported:
        raise SystemExit(f"module uses {unsupported} instruction(s) outside the wasm profile. Nothing was written.")
    wasm = bytes.fromhex(lines[2].strip().strip('"'))
    out.write_bytes(wasm)
    return {
        "input": str(module),
        "input_sha256": hashlib.sha256(bf).hexdigest(),
        "output": str(out),
        "wasm_bytes": len(wasm),
        "wasm_sha256": hashlib.sha256(wasm).hexdigest(),
        "unsupported_instructions": unsupported,
        "dropped_contracts": dropped,
        "backend_sha256": hashlib.sha256(BACKEND.read_bytes()).hexdigest(),
        "backend_program_id": guest_info.get("program_id"),
        "guest_compiler_sha256": guest_info.get("compiler_sha256"),
        "backend_vm_steps": target.get("steps"),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("module", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, default=ROOT / "target/wasm")
    ap.add_argument("--allow-unsupported", action="store_true")
    ap.add_argument("--drop-contracts", action="store_true", help="leave out the module's contracts, which this code cannot check")
    args = ap.parse_args()
    report = compile_to_wasm(args.module, args.out, args.work, args.drop_contracts, args.allow_unsupported)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
