#!/usr/bin/env python3
"""Build, guest-verify, translation-validate, Lean-prove, and package BAIFAI OS + Beacon for AWS ARM64 UEFI.

Zero C, zero Rust, zero Go, and zero Linux enter the target server image.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "native"))
sys.path.insert(0, str(ROOT / "os/aws"))

import prove as lean_prove
import validate as native_validate
import default_site
import pe_efi

BASE_VMA = 0x1000


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise ValueError("BAIFAI AWS OS build failed: " + msg)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def find_toolchain(out_dir: Path) -> tuple[Path, Path, Path]:
    cli = out_dir / "toolchain/baifai"
    if not cli.exists():
        cli = ROOT / "target/release/baifai"
    guest = out_dir / "toolchain/rebuilt.bf"
    if not guest.exists():
        guest = ROOT / "target/baifai/rebuilt.bf"
    require(cli.is_file() and guest.is_file(), "missing BAIFAI CLI or rebuilt guest compiler")

    host_triple = subprocess.check_output(["rustc", "-vV"], text=True)
    triple = next(line.split()[1] for line in host_triple.splitlines() if line.startswith("host:"))
    sysroot = Path(subprocess.check_output(["rustc", "--print", "sysroot"], text=True).strip())
    llvm_bin = sysroot / "lib/rustlib" / triple / "bin"
    require((llvm_bin / "rust-lld").is_file() and (llvm_bin / "rust-objcopy").is_file(),
            "missing rust-lld or rust-objcopy")
    return cli, guest, llvm_bin


def build(out_dir: Path, run_lean: bool = True) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    cli, guest, llvm_bin = find_toolchain(out_dir)
    guest_sha = sha256_file(guest)
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))

    # 1. Concatenate BAIFAI AWS OS + Beacon kernel with BAIFAI native AArch64 emitter
    aws_src = (ROOT / "os/aws/kernel.bfc").read_text()
    emitter_src = (ROOT / "os/pi3/emitter.bfc").read_text()
    combined_src = aws_src + "\n" + emitter_src
    kernel_bfc = out_dir / "kernel.bfc"
    kernel_bf = out_dir / "kernel.bf"
    kernel_bfc.write_text(combined_src)

    # 2. Enforce strict totality gate via rebuilt BAIFAI guest compiler
    r = subprocess.run(
        [str(cli), "build-total", str(kernel_bfc), str(kernel_bf), "--no-cache", "--json"],
        env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180,
    )
    if r.returncode != 0:
        raise RuntimeError(f"build-total failed:\n{r.stdout}\n{r.stderr}")
    (out_dir / "proof.json").write_text(r.stdout)
    proof = json.loads(r.stdout)
    require(
        proof["success"] and proof["total_proven"]
        and proof["guest"]["cross_checked"]
        and proof["guest"]["compiler_sha256"] == guest_sha
        and all(v["certificate"]["status"] == "proven" for v in proof["verification"]),
        "missing strict totality or guest cross-check evidence",
    )

    # 3. Inspect guest binary and lower to native AArch64 PIC assembly + op records
    wire = subprocess.check_output(
        [str(cli), "inspect", str(kernel_bf), "--source", "--no-cache"],
        env=env, text=True, timeout=60,
    )
    (out_dir / "kernel.json").write_text(wire)
    subprocess.run(
        [sys.executable, str(ROOT / "os/pi3/backend.py"), str(out_dir / "kernel.json"), str(out_dir)],
        check=True, timeout=60,
    )

    # 4. Generate default Beacon website catalog assembly blob
    raw_files = {k: v.encode("utf-8") for k, v in default_site.DEFAULT_FILES.items()}
    bank_bytes = default_site.build_bank_bytes(raw_files)
    default_site.emit_assembly(bank_bytes, out_dir / "site.S", out_dir / "default_bank.bin")

    # 5. Assemble ONLY pure AArch64 .S files (0 C files, 0 Rust files) & link ELF + raw payload
    clang_asm = ["clang", "--target=aarch64-none-elf", "-mcpu=neoverse-n1"]
    subprocess.run(
        [*clang_asm, f"-I{ROOT / 'os/aws'}", "-c", str(ROOT / "os/aws/boot.S"), "-o", str(out_dir / "boot.o")],
        check=True, timeout=60,
    )
    subprocess.run(
        [*clang_asm, "-c", str(out_dir / "kernel.S"), "-o", str(out_dir / "kernel.o")],
        check=True, timeout=60,
    )
    subprocess.run(
        [*clang_asm, "-c", str(out_dir / "site.S"), "-o", str(out_dir / "site.o")],
        check=True, timeout=60,
    )
    elf_path = out_dir / "kernel.elf"
    map_path = out_dir / "kernel.map"
    payload_path = out_dir / "payload.bin"
    subprocess.run(
        [
            str(llvm_bin / "rust-lld"), "-flavor", "gnu",
            f"-Map={map_path}", "-T", str(ROOT / "os/aws/layout.ld"),
            str(out_dir / "boot.o"), str(out_dir / "kernel.o"), str(out_dir / "site.o"),
            "-o", str(elf_path),
        ],
        check=True, timeout=60,
    )
    subprocess.run(
        [str(llvm_bin / "rust-objcopy"), "-O", "binary", str(elf_path), str(payload_path)],
        check=True, timeout=60,
    )

    # 6. Independent AArch64 Machine-Code Translation Validation (native/validate.py at base=0x1000)
    raw_guest_sha = native_validate.guest_digest(kernel_bf.read_bytes(), proof)
    checked = json.loads(subprocess.check_output(
        [str(cli), "check", str(kernel_bf), "--strict-total", "--no-cache", "--json"],
        env=env, text=True, timeout=60,
    ))
    require(checked["success"] and checked["program_id"] == proof["program_id"], "program_id mismatch")
    module = json.loads(wire)
    elf_bytes = elf_path.read_bytes()
    payload_bytes = payload_path.read_bytes()
    code, offsets, first = native_validate.linked_text(elf_bytes, payload_bytes, base=BASE_VMA)
    tr = native_validate.validate(module, code, offsets)
    tr.update(
        text_address=first,
        payload_sha256=sha256_bytes(payload_bytes),
        elf_sha256=sha256_bytes(elf_bytes),
        program_id=checked["program_id"],
        guest_sha256=raw_guest_sha,
        compiler_sha256=guest_sha,
        total_module_sha256=sha256_file(kernel_bf),
    )
    (out_dir / "translation.json").write_text(json.dumps(tr, indent=2) + "\n")

    # 7. Guest-compiled test suite + exhaustive 4,762-word BAIFAI `emit` equivalence check against linked bytes!
    symbols = {
        p[-1]: int(p[0], 16) - BASE_VMA
        for line in map_path.read_text().splitlines()
        if len(p := line.split()) == 5 and p[0] != "VMA"
    }
    linked_code = payload_bytes[symbols["kernel_begin"] : symbols["kernel_end"]]
    linked_ops = payload_bytes[symbols["ops_begin"] : symbols["ops_end"]]
    require(linked_code == code and len(linked_code) == len(linked_ops) and len(linked_code) % 4 == 0,
            "kernel code and ops sections misaligned")

    test_src = combined_src + "\n" + (ROOT / "os/aws/tests.bfc").read_text()
    word_asserts = []
    for i in range(0, len(linked_code), 4):
        op = struct.unpack_from("<I", linked_ops, i)[0]
        want = struct.unpack_from("<I", linked_code, i)[0]
        word_asserts.append(f"(assert (== (@emit {op} {i // 4}) {want}))")
        if len(word_asserts) == 256 or i + 4 == len(linked_code):
            chunk_idx = i // (4 * 256)
            test_src += f"\ntest check_emit_chunk_{chunk_idx}:(do {' '.join(word_asserts)})\n"
            word_asserts.clear()
    test_src += "\ntest check_emit_invalid:(assert (== (@emit 0 0) 0))\n"

    with tempfile.TemporaryDirectory(dir=out_dir) as work:
        wpath = Path(work)
        (wpath / "test.bfc").write_text(test_src)
        tb = json.loads(subprocess.check_output(
            [str(cli), "self-build", "test.bfc", "test.bf", "--compiler", str(guest), "--cross-check", "--json"],
            cwd=wpath, env=env, text=True, timeout=180,
        ))
        trun = json.loads(subprocess.check_output(
            [str(cli), "run", "test.bf", "--no-cache", "--max-steps", "50000000", "--json"],
            cwd=wpath, env=env, text=True, timeout=180,
        ))
        require(
            tb["cross_checked"] and tb["compiler_sha256"] == guest_sha
            and trun["success"] and all(t["status"] == "passed" for t in trun["tests"]),
            "guest test suite or emitter equivalence check failed",
        )

    # 8. Optional Lean 4 Formal Machine-Code Equivalence Proof (Arm64.lean)
    lean_report = None
    if run_lean:
        lean_report = lean_prove.prove(module, code, offsets, out_dir / "Checked.lean")
        (out_dir / "native.json").write_text(json.dumps(lean_report, indent=2) + "\n")

    # 9. Wrap into PE32+ UEFI Application (BOOTAA64.EFI) and verify zero C / zero Rust symbols
    purity = pe_efi.check_elf_purity(elf_bytes, payload_bytes)
    efi_bytes = pe_efi.build_pe_efi(payload_bytes)
    efi_info = pe_efi.verify_pe_efi(efi_bytes, payload_bytes)
    efi_info.update(purity)
    efi_path = out_dir / "BOOTAA64.EFI"
    efi_path.write_bytes(efi_bytes)

    # 10. Record unsigned evolution feedback draft linked to this guest-built AWS OS module
    fb_items = json.loads((ROOT / "os/aws/feedback.json").read_text())
    fn_map = {d["bind"]: d for d in module["declarations"] if d.get("k") == "fn"}
    proposals = []
    for item in fb_items:
        node = item["node"]
        cur_insts = len(fn_map[node]["body"]["b"][0]["i"])
        witness = {
            "current_inst_count": cur_insts,
            "proposed_gene_name": item["name"],
            "projected_inst_count": item["projected_instructions"],
            "proposed_signature": {k: item[k] for k in ("operation", "observation", "acceptance")},
        }
        proposals.append({"category": item["category"], "node_id": node, "witness": witness})
    first_prop = proposals[0]
    receipt = json.loads(subprocess.check_output(
        [
            str(cli), "evolve", "report", str(kernel_bf),
            "--genes-dir", str(ROOT / "genes"),
            "--submitter", "aws-os-build",
            "--fit", "minor-friction",
            "--friction-category", first_prop["category"],
            "--friction-node", first_prop["node_id"],
            "--counterfactual", json.dumps(first_prop["witness"]),
            "--additional-proposals", json.dumps(proposals[1:]),
            "--out", str(out_dir / "draft.json"),
            "--json",
        ],
        cwd=ROOT, env=env, text=True, timeout=60,
    ))
    clusters = json.loads(subprocess.check_output(
        [
            str(cli), "evolve", "cluster",
            "--receipts", str(out_dir / "draft.json"),
            "--genes-dir", str(ROOT / "genes"),
            "--json",
        ],
        cwd=ROOT, env=env, text=True, timeout=60,
    ))
    (out_dir / "local-backlog.json").write_text(json.dumps(clusters, indent=2) + "\n")

    report = {
        "target": "AWS EC2 ARM64 (Graviton UEFI -> Bare-Metal BAIFAI OS + Beacon)",
        "program_id": proof["program_id"],
        "compiler_sha256": guest_sha,
        "guest_cross_checked": True,
        "strict_total_proven": len(proof["verification"]),
        "a64_words": len(code) // 4,
        "a64_bytes": len(code),
        "max_stack_bytes": tr["max_stack_bytes"],
        "guest_tests_passed": len(trun["tests"]),
        "lean_proof": lean_report,
        "efi": efi_info,
        "evolution_draft_receipt": receipt["receipt_id"],
        "evolution_proposals": len(fb_items),
    }
    (out_dir / "build.json").write_text(json.dumps(report, indent=2) + "\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "target/os-aws")
    parser.add_argument("--no-lean", action="store_true")
    args = parser.parse_args()
    rep = build(args.out, run_lean=not args.no_lean)
    print(json.dumps(rep, indent=2))
