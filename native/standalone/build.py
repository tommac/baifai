"""Bootstrap the standalone BAIFAI VM and build the pinned Beacon release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile

from aot import emit, linked
from compact import lower

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT/"target/standalone"
SOURCE = ROOT/"compiler/compiler.bf2.json"
SERVER = ROOT/"baifaiWbServer/server.bfc"
PINS = HERE/"beacon.json"
ORIGIN = ["values.go", "guest.go", "program.go", "pins.go", "origin.go"]
TESTS = ["origin_test.go", "program_test.go"]
ENV = dict(os.environ, CGO_ENABLED="0", GOFLAGS="", GOWORK="off", GOTOOLCHAIN="local",
           GOCACHE=str(OUT/"cache"), GOMAXPROCS="4")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def run(*args, env=ENV, capture=False):
    result = subprocess.run(args, check=True, env=env, cwd=OUT,
                            stdout=subprocess.PIPE if capture else None, timeout=300)
    return result.stdout


def generate(filename, decls, aliases):
    (OUT/filename).write_text("\n".join(emit(decls, aliases)) + "\n", encoding="utf-8")


def build(name, files, env=ENV):
    run("go", "build", "-trimpath", "-buildvcs=false", "-ldflags=-s -w", "-o", name, *files, env=env)


def bootstrap():
    doc = json.loads(SOURCE.read_bytes())
    # The archived compiler and the general development toolchain retain
    # their original bytes. Specialize only the standalone VM.
    lookup = json.loads((HERE/"lookup.bf2.json").read_bytes())
    index, = [i for i, d in enumerate(doc["declarations"]) if d["bind"] == lookup["bind"]]
    doc["declarations"][index] = lookup
    doc["declarations"].append(json.loads((HERE/"entry.bf2.json").read_bytes()))
    source = json.dumps(doc, separators=(",", ":")).encode()
    (OUT/"vm.bf2.json").write_bytes(source)
    generate("seed.go", doc["declarations"], doc["aliases"])
    build("seed", ["values.go", "driver.go", "seed.go"])
    run("./seed", "compile", "vm.bf2.json", "first.bf")
    # The final executable must come from the guest-produced binary. Read it
    # through BAIFAI's decoder and static checker, including resolved SCC calls.
    module = json.loads(run("./seed", "decode", "first.bf", capture=True))
    generate("guest.go", linked(module), {})
    build("baifai", ["values.go", "driver.go", "guest.go"])
    run("./baifai", "compile", "vm.bf2.json", "rebuilt.bf")
    first = (OUT/"first.bf").read_bytes()
    require(first == (OUT/"rebuilt.bf").read_bytes(), "VM fixed point failed")
    second = json.loads(run("./baifai", "decode", "rebuilt.bf", capture=True))
    require(module == second, "VM decoder mismatch")
    run("./baifai", "compile", SOURCE, "compiler.bf")
    compiler = (OUT/"compiler.bf").read_bytes()
    require(sha(compiler) == "4542965b0d9f24e64b836ee3ffa89f052a994f8381b8c882ae52fd8ca6906fe0",
            "maintained compiler changed, requalify the backend and guest ABI")
    print("BAIFAI fixed point", len(first), sha(first), flush=True)
    return dict(vm_sha256=sha(first), vm_source_sha256=sha(source), compiler_sha256=sha(compiler))


def tests(file, budget=50000):
    rows = run("./baifai", "test", file, str(budget), capture=True)
    results = [json.loads(line) for line in rows.splitlines()]
    require(results and all(row[1] is True for row in results), "VM test failure")
    print(file, len(results), "guest tests passed", flush=True)
    return results


def attest(raw, pins, nodes):
    """Reattach prior evidence only to the exact independently proven program."""
    require(sha(raw) == pins["guest_sha256"], "changed guest needs fresh independent proof")
    certs = pins["certificates"]
    pure = {key for key, node in nodes if node[2] == 0 and node[5] == 0}
    require(pure == set(certs) and len(certs) == 11, "unexpected proof coverage")
    payload = bytearray(raw[48:])
    payload.append(len(certs))
    for key, cert in sorted(certs.items()):
        data = json.dumps(cert, separators=(",", ":")).encode()
        require(len(data) < 128 and cert["status"] == "proven", "unsupported certificate")
        payload.extend(bytes.fromhex(key) + bytes([len(data)]) + data)
    header = raw[:8] + struct.pack("<HHI", 6, 0, len(payload)) + hashlib.sha256(payload).digest()
    full = header + payload
    require(sha(full) == pins["certified_sha256"], "prior proof image differs")
    return full


def beacon(report):
    pins = json.loads(PINS.read_bytes())
    source = SERVER.read_bytes()
    wire = json.dumps(lower(source.decode()), sort_keys=True, separators=(",", ":")).encode()
    (OUT/"server.wire.json").write_bytes(wire)
    run("./baifai", "compile", "server.wire.json", "server.core.bf")
    raw = (OUT/"server.core.bf").read_bytes()
    program = run("./baifai", "check", "server.core.bf", capture=True).decode().strip()
    require(program == pins["program"], "unexpected program ID")
    module = json.loads(run("./baifai", "decode", "server.core.bf", capture=True))
    image = attest(raw, pins, module[2])
    (OUT/"server.bf").write_bytes(image)
    rows = tests("server.core.bf")
    require([row[0] for row in rows] == ["catalog", "defaults", "delivery", "discovery",
            "headers", "isolation", "listener", "validators"], "guest test set changed")
    (OUT/"pins.go").write_text(f'''package main
const guestBytes = {len(raw)}
const guestSHA = "{sha(raw)}"
const certifiedSHA = "{sha(image)}"
const guestID = "{program}"
''')
    report.update(program=program, source_sha256=sha(source), binary_sha256=sha(image),
                  wire_sha256=sha(wire), tests=rows, prior_certificates=len(pins["certificates"]))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--linux", action="store_true", help="also emit static Linux amd64 origin")
    cli.add_argument("--race", action="store_true", help="run Go race checks on the build machine")
    args = cli.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in ("driver.go", "values.go", "origin.go", "program.go", *TESTS):
        shutil.copyfile(HERE/name, OUT/name)
    report = bootstrap()
    require(len(tests("rebuilt.bf", 50000000)) == 4, "compiler self-tests missing")
    core = tests(ROOT/"examples/core.bf")
    io = tests(ROOT/"examples/io.bf")
    require(core == [["test.arithmetic", True, 52, 52, ""], ["test.loop_sum", True, 609, 6, ""]]
            and io == [["test.greeting", True, 12, 0, "hello swarm\n1700000000\n"]],
            "reference output, execution steps or contract steps differ")
    beacon(report)
    run("go", "vet", *ORIGIN, *TESTS)
    run("go", "test", "-count=1", *ORIGIN, *TESTS)
    if args.race:
        run("go", "test", "-race", "-count=1", *ORIGIN, *TESTS,
            env=dict(ENV, CGO_ENABLED="1"))
    release = ROOT/"target/release"
    release.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        exe = Path(tmp)/"wbserver"
        build(exe, ORIGIN)
        report["origin_sha256"] = sha(exe.read_bytes())
        if args.linux:
            build("wbserver-linux-amd64", ORIGIN, dict(ENV, GOOS="linux", GOARCH="amd64"))
            report["linux_sha256"] = sha((OUT/"wbserver-linux-amd64").read_bytes())
        exe.replace(release/"wbserver")
    (OUT/"report.json").write_text(json.dumps(report, indent=2)+"\n")
    print("Beacon ready", report["program"])


if __name__ == "__main__":
    main()
