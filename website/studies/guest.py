"""Use the BAIFAI compiler at the pinned revision and require host agreement."""
import hashlib
import json
from pathlib import Path
import subprocess

COMPILER = "4542965b0d9f24e64b836ee3ffa89f052a994f8381b8c882ae52fd8ca6906fe0"


def compile_guest(cli, source, output, *, prove=False):
    cli, source, output = (Path(p).resolve() for p in (cli, source, output))
    compiler = cli.parents[1] / "baifai/rebuilt.bf"
    if hashlib.sha256(compiler.read_bytes()).hexdigest() != COMPILER:
        raise ValueError("Unexpected guest compiler. Check the pinned bootstrap.")

    def run(*args):
        return subprocess.check_output([cli, *args], cwd=output.parent, timeout=120)

    def inspect(module):
        return run("inspect", module, "--source", "--no-cache")

    # At 363516f the guest accepts core JSON. The host lowers compact
    # syntax and can attach proofs. Only the guest output is executed.
    host = output.with_suffix(".lowered.bf")
    wire = output.with_suffix(".wire.json")
    lowering = json.loads(run("build-total" if prove else "assemble", source, host,
                              "--no-cache", "--json"))
    wire.write_bytes(inspect(host))
    result = json.loads(run("self-build", wire, output, "--compiler", compiler,
                            "--cross-check", "--json"))
    if not (result["success"] and result["cross_checked"] and not result["partial"]
            and result["compiler_sha256"] == COMPILER and lowering["success"]
            and (not prove or lowering["total_proven"])
            and result["program_id"] == lowering["program_id"]
            and inspect(output) == wire.read_bytes()
            and result["sha256"] == hashlib.sha256(output.read_bytes()).hexdigest()):
        raise ValueError("Guest build and reference disagree")
    return {k:result[k] for k in ("compiler_sha256", "sha256", "program_id", "cross_checked")}
