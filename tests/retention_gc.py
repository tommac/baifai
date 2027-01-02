"""Isolated guest build of the collector used for compiler replay.

python3 -B tests/retention_gc.py CLI GUEST [NATIVE]
Only an exact private copy can be changed. The pins identify a runtime,
not a proof of its memory safety or of native execution.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from guarantees import digest, require

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "toolchain/native_rt.bfc"
PATCH = ROOT / "compiler/successors/retention"
SOURCE = "7891d96856b1382ee881595a9a1136cf52c4ea92d3309d499fa492501c88ef83"
RESULT = "f0b01be366bccfb14f9d39c38cc319f2ac3611eec36b0e34712bcb74775065e9"
IMAGE = "eb3d28f7114bdf6b967d7de968d130064cabec7d5438fe6886024af947362368"
GUEST = "e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb"
PARTS = {
    "gc": "0276ac76f6b9cbc168f151ff249e67e1df2286194f560845059dcf32ed29dfa0",
    "gct": "18e8dc723cb39a7aa5ab249564e5b52779d0c64bf26c869b50db633b04805cc4",
    "gco": "e88a0a1be7e4f24d6b8f56bcf6b894156bca071b39ca37975fe703df798b245b",
}


def inputs():
    return [Path(__file__).resolve(), BASE, *(PATCH / (name + ".bfc.inc") for name in PARTS)]


def checked(name, body):
    require(sha256(body).hexdigest() == PARTS[name], "changed collector declaration " + name)
    return body


def prepare(cli: Path, runtime_source: Path):
    """Install the pinned declarations via part/put in a caller-owned copy."""
    require(not runtime_source.is_symlink() and runtime_source.is_file()
            and runtime_source.stat().st_nlink == 1 and not runtime_source.samefile(BASE),
            "collector requires a private copy")
    paths = [cli, *inputs()]
    before = list(map(digest, paths))
    require(digest(BASE) == digest(runtime_source) == SOURCE, "different collector base")
    parts = {k: checked(k, (PATCH / (k + ".bfc.inc")).read_bytes()) for k in PARTS}
    for name, body in parts.items():
        shown = subprocess.check_output([cli, "part", runtime_source, name], timeout=60)
        header = shown.splitlines(keepends=True)[0]
        require(header.startswith((";; part " + name + " ").encode()), "missing " + name)
        subprocess.run([cli, "put", runtime_source], input=header + body, check=True,
                       stdout=subprocess.PIPE, timeout=60)
    require(digest(runtime_source) == RESULT, "different collector or unrelated source edit")
    require(before == list(map(digest, paths)), "collector input changed during preparation")
    return RESULT


def controls(cli, source):
    # These are identity controls. Functional comparisons run on the backend.
    changes = [
        ("gc", b"(@sg 272 0)", b"0"),
        ("gc", b"(@rep1 cache (wadd cache 65536) 0)", b"0"),
        ("gct", b"(@old old)", b"true"),
        ("gct", b"(== (@raw.ld8 typ) $0)", b"true"),
        ("gct", b"(@raw.cmp old $1 (wmul $2 8))", b"(@raw.cmp old $1 24)"),
        ("gco", b"(wadd n (ushr n 4))", b"(wsub n 1)"),
    ]
    for name, old, new in changes:
        body = (PATCH / (name + ".bfc.inc")).read_bytes()
        require(body.count(old) == 1, "missing collector control")
        try:
            checked(name, body.replace(old, new))
        except AssertionError:
            continue
        raise AssertionError("altered fragment accepted")
    for path in (BASE, source):
        original = digest(path)
        try:
            prepare(cli, path)
        except AssertionError:
            require(digest(path) == original, "refusal changed the source")
            continue
        raise AssertionError("collector accepted its original path or a patched base")
    return len(changes) + 2


def test(cli, guest, folder, native=None):
    cli, guest = cli.resolve(), guest.resolve()
    require(digest(guest) == GUEST, "different guest")
    source = folder / "native_rt.bfc"
    shutil.copyfile(BASE, source)
    prepare(cli, source)
    rejected = controls(cli, source)

    def build(src, image):
        answer = json.loads(subprocess.check_output(
            [cli, "self-build", src, image, "--compiler", guest, "--max-steps",
             "9000000000", "--cross-check", "--json"], timeout=240))
        require(answer["success"] is answer["cross_checked"] is True
                and answer["compiler_sha256"] == GUEST == digest(guest)
                and answer["source_sha256"] == digest(src)
                and answer["sha256"] == digest(image), "guest build mismatch")

    runtime = folder / "native_rt.bf"
    build(source, runtime)
    require(digest(runtime) == IMAGE and digest(source) == RESULT, "different collector image")
    report = dict(runtime=IMAGE, rejected=rejected, native_refinement="unproven")
    if native:
        reference = folder / "reference.bf"
        build(BASE, reference)
        # The Linux adapter imports this same module by filename.
        if sys.platform.startswith("linux"):
            for item in (reference, runtime):
                dest = folder / item.stem
                dest.mkdir()
                shutil.copyfile(item, dest / "native_rt.bf")
                adapter = dest / "native_linux.bfc"
                shutil.copyfile(ROOT / "toolchain/native_linux.bfc", adapter)
                build(adapter, dest / "linux.bf")
            reference, runtime = (folder / item.stem / "linux.bf" for item in (reference, runtime))
        report["native"] = {}
        for name, count in (("maps", "10"), ("versions", "40")):
            app = folder / (name + ".bf")
            build(ROOT / "tests" / (name + ".bfc"), app)
            outputs = []
            for rt in (reference, runtime):
                exe = folder / (name + str(len(outputs)))
                subprocess.run([native, app, rt, exe], check=True, timeout=180)
                exe.chmod(0o700)
                outputs.append(subprocess.check_output([exe, "0", count], timeout=240))
                if name == "versions":
                    outputs.append(subprocess.check_output([exe, "0", count], timeout=240,
                                   env=dict(os.environ, BAIFAI_MAX_MEMORY="26")))
            require(outputs[0] and len(set(outputs)) == 1, name + " changed")
            report["native"][name] = sha256(outputs[0]).hexdigest()
    require(digest(BASE) == SOURCE and digest(source) == RESULT, "runtime source drift")
    return report


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit("usage: retention_gc.py CLI GUEST [NATIVE]")
    with tempfile.TemporaryDirectory() as directory:
        print(json.dumps(test(Path(sys.argv[1]), Path(sys.argv[2]), Path(directory),
                              Path(sys.argv[3]).resolve() if len(sys.argv) == 4 else None)))
