"""Run the certified scheduler library directly on an ARM64 development host."""
import json
from pathlib import Path
import platform
import subprocess
import tempfile

from validate import digest, linked_text, require, validate

ROOT = Path(__file__).resolve().parents[1]
HOST = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
SOURCE = ROOT / "experiments/pi3/kernel.bfc"
HARNESS = """
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>
extern uint64_t tick(uint64_t, uint64_t);
int main(void) {
    for (int s = 0; s < 32; ++s)
        for (int t = 0; t < 8; ++t)
            printf("%" PRIu64 "\\n", tick(s * 256 + 255, t));
    return 0;
}
"""


def check():
    require(platform.machine() in ("arm64", "aarch64"), "requires an ARM64 host")
    source = SOURCE.read_bytes()
    folder = ROOT / "target/native" / ("library-" + digest(source))
    proof = json.loads((folder / "verified.json").read_bytes())
    code = (folder / "functions.bin").read_bytes()
    require(proof["verified"] and proof["source_sha256"] == digest(source)
            and proof["text_sha256"] == digest(code)
            and proof["compiler_sha256"] == digest(GUEST.read_bytes())
            and proof["proof"]["sha256"] == digest((folder / "Checked.lean").read_bytes()),
            "stale library or missing proof")
    _, offsets, _ = linked_text((folder / "kernel.elf").read_bytes(), code)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        d = Path(temp)

        def run(*args):
            return subprocess.check_output(args, cwd=d, timeout=90)

        # Recheck against fresh guest bytes before executing native code.
        (d / "input.bfc").write_bytes(source)
        run(HOST, "self-build", "input.bfc", "input.bf", "--compiler", GUEST, "--cross-check")
        require(digest((d / "input.bf").read_bytes()) == proof["guest_sha256"], "different guest build")
        module = json.loads(run(HOST, "inspect", "input.bf", "--source", "--no-cache"))
        validate(module, code, offsets)
        require(next(n for n in module["declarations"] if n["bind"] == "tick")["in"] ==
                ["i64", "i64"], "wrong ABI")
        symbol = "_tick" if platform.system() == "Darwin" else "tick"
        (d / "functions.bin").write_bytes(code)
        (d / "entry.S").write_text(f""".text
.balign 16
.global {symbol}
{symbol}:
    b Lcode + {offsets['tick']}
.balign 16
Lcode:
    .incbin "functions.bin"
""")
        (d / "main.c").write_text(HARNESS)
        run("clang", "-std=c11", "-Wall", "-Werror", "main.c", "entry.S", "-o", "check")
        require(code in (d / "check").read_bytes(), "linker changed the native instructions")
        values = list(map(int, run("./check").splitlines()))
        require(len(values) == 256 and all(0 <= n < 8192 for n in values), "bad scheduler output")
        checks = [f"(assert (== (@tick {i // 8 * 256 + 255} {i % 8}) {n}))"
                  for i, n in enumerate(values)]
        (d / "cases.bfc").write_text(source.decode() + "\ntest hardware:(do " + " ".join(checks) + ")\n")
        run(HOST, "self-build", "cases.bfc", "cases.bf", "--compiler", GUEST, "--cross-check")
        result = json.loads(run(HOST, "run", "cases.bf", "--no-cache", "--max-steps", "1000000", "--json"))
        require(result["success"] and [t["status"] for t in result["tests"]] == ["passed"],
                "guest and hardware disagree")
        print(json.dumps(dict(host=platform.system(), arch=platform.machine(), transitions=len(values),
                              text_sha256=digest(code), guest_sha256=proof["guest_sha256"])))


if __name__ == "__main__":
    check()
