"""Build a position-independent AArch64 function library, publishing only after proof."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import prove
import validate

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "verification"))
import run as semantics

HOST = semantics.HOST
GUEST = semantics.GUEST


def build(path):
    data = path.read_bytes()
    name = "library-" + validate.digest(data)
    base = ROOT / "target/native"
    base.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as stage:
        d = Path(stage)
        source = d / ("source.json" if data.lstrip().startswith(b"{") else "source.bfc")
        source.write_bytes(data)
        semantics.prepare()
        cert = semantics.verify(name, source)

        def run(*args):
            return subprocess.check_output(args, cwd=d, env=dict(os.environ, BAIFAI_COMPILER=str(GUEST)))

        report = run(HOST, "build-total", source.name, "kernel.bf", "--no-cache", "--json")
        (d / "proof.json").write_bytes(report)
        ir = run(HOST, "inspect", "kernel.bf", "--source", "--no-cache")
        (d / "kernel.json").write_bytes(ir)
        run(sys.executable, "-B", ROOT / "os/pi3/backend.py", "kernel.json", d)
        triple = next(line.split()[1] for line in run("rustc", "-vV").decode().splitlines()
                      if line.startswith("host:"))
        llvm = Path(run("rustc", "--print", "sysroot").decode().strip()) / "lib/rustlib" / triple / "bin"
        run("clang", "--target=aarch64-none-elf", "-mcpu=cortex-a53", "-c", "kernel.S", "-o", "kernel.o")
        run(llvm / "rust-lld", "-flavor", "gnu", "-T", ROOT / "native/library.ld",
            "kernel.o", "-o", "kernel.elf")
        run(llvm / "rust-objcopy", "-O", "binary", "kernel.elf", "kernel8.img")
        result = validate.verify_build(d, HOST, GUEST)
        validate.require(result["guest_sha256"] == cert["output_sha256"] and
                         result["compiler_sha256"] == cert["compiler_sha256"] and
                         result["program_id"] == cert["program_id"], "pass and native evidence differ")
        code, offsets, _ = validate.linked_text((d / "kernel.elf").read_bytes(),
                                                 (d / "kernel8.img").read_bytes())
        validate.require(code == (d / "kernel8.img").read_bytes() and
                         offsets == json.loads((d / "offsets.json").read_text()),
                         "library text or export mismatch")
        result["proof"] = prove.prove(json.loads(ir), code, offsets, d / "Checked.lean")
        result["passes"] = cert
        result["source_sha256"] = validate.digest(data)
        result["artifact"] = "functions.bin"
        (d / "functions.bin").write_bytes(code)
        (d / "verified.json").write_text(json.dumps(result, indent=2) + "\n")
        dest = base / name
        dest.mkdir(exist_ok=True)
        # The receipt is the commit point. A prior success for different source
        # bytes has a different directory, and all artifacts have pinned digests.
        (dest / "verified.json").unlink(missing_ok=True)
        for file in ("kernel.bf", "kernel.elf", "proof.json", "Checked.lean",
                     "offsets.json", "functions.bin", "verified.json"):
            (d / file).replace(dest / file)
        print(f"{len(offsets)} exports, {len(code)} verified code bytes in {dest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    build(parser.parse_args().source.resolve(strict=True))
