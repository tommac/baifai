"""Guest-compile Beacon and its Linux effects, embed a verified site, link two static PIEs."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from baifaiWbServer.package import package
from elf import verify
from emit import emit
from search import generate

GUEST = ROOT/"target/standalone"
OUT = ROOT/"target/native-linux"


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def guest(*args):
    return subprocess.check_output([GUEST/"baifai", *args], timeout=120)


def compile_guest(work):
    pin = json.loads((GUEST/"report.json").read_bytes())
    pinned = json.loads((ROOT/"native/standalone/beacon.json").read_bytes())
    core = work/"server.core.bf"
    linux = work/"linux.bf"
    guest("compile", GUEST/"server.wire.json", core)
    require(sha256(core.read_bytes()).hexdigest() == pinned["guest_sha256"]
            and guest("check", core).decode().strip() == pin["program"] == pinned["program"],
            "guest output does not match the certified program")
    guest("compile", HERE/"linux.bf2.json", linux)
    os_id = guest("check", linux).decode().strip()
    # Resetting the request arena is valid only for the reviewed accept loop.
    # Requalify its live values when changing the OS module.
    require(os_id == "b87f992b3b87cc3ae2602329425093cc350f442434f11f11fb316197940ee35b",
            "changed Linux interface needs a fresh lifetime and effect review")
    for path, expected in [(core, [r[0] for r in pin["tests"]]),
                           (linux, ["frames", "mock_session", "native_values"])]:
        tests = [json.loads(row) for row in guest("test", path).splitlines()]
        require([row[0] for row in tests] == expected and all(row[1] is True for row in tests),
                "guest test failed or missing")
    modules = [json.loads(guest("decode", path)) for path in (core, linux)]
    (work/"program.h").write_text("\n".join(emit(*modules)) + "\n")
    return dict(program=pin["program"], linux=os_id, compiler=pin["compiler_sha256"])


def embed(bundle, work):
    # Repackage the public directory with the existing path, size, certificate
    # and self-build gates. Never consume an unchecked path from the manifest.
    clean = work/"checked"
    require(not bundle.is_symlink(), "bundle symlink")
    package(bundle/"site", clean)
    for name in ("server.bf", "manifest.json"):
        path = bundle/name
        require(not path.is_symlink() and path.is_file() and
                path.read_bytes() == (clean/name).read_bytes(), "release mismatch " + name)
    manifest = (clean/"manifest.json").read_bytes()
    files = json.loads(manifest)["files"]
    docs = json.loads((clean/"site/agents/catalog.json").read_bytes())
    (work/"index.h").write_text(generate(docs))
    blob = bytearray()

    def span(data):
        start = len(blob)
        blob.extend(data)
        return start, len(data)

    def string(s):
        return span(s.encode("ascii")+b"\0")[0]

    rows, urls = [], {}
    for i, (name, digest) in enumerate(sorted(files.items())):
        url = "/" + name
        ext = Path(name).suffix[1:]
        require(ext and len(ext) <= 64, "missing or invalid extension")
        urls[url] = i
        if url.endswith("/index.html"):
            urls[url[:-10]] = i
        rows.append((string("site/"+name), string(ext), string('"'+digest+'"'),
                     *span((clean/"site"/name).read_bytes())))
    lines = ['extern const u8 blob[] __attribute__((visibility("hidden")));', f'static const usize asset_count={len(rows)};',
             'static const unsigned assets[][5]={']
    lines.extend("{%d,%d,%d,%d,%d}," % row for row in rows)
    lines += ['};', 'static V catalog;', f'static V pairs[{len(urls)*2}];',
              'static const unsigned urls[][2]={']
    lines.extend("{%d,%d}," % (string(url), i) for url, i in sorted(urls.items()))
    lines += ['};', """
static V string_at(unsigned pos) { return vstr(blob+pos,length((const char*)blob+pos)); }
static void init_catalog(void) {
    usize count=sizeof urls/sizeof *urls;
    for (usize i=0;i<count;i++) {
        pairs[2*i]=string_at(urls[i][0]);
        pairs[2*i+1]=vint(urls[i][1]);
    }
    catalog=(V){MAP,(i64)count,pairs};
}
static const char *asset_path(usize i) { return (const char*)blob+assets[i][0]; }
static V asset_mime(usize i) { return bf_mime(string_at(assets[i][1])); }
static V asset_tag(usize i) { return string_at(assets[i][2]); }
static V asset_body(usize i) { return vbytes(blob+assets[i][3],assets[i][4]); }
"""]
    for name, data in [("embedded_manifest", manifest), ("certificate", (clean/"server.bf").read_bytes())]:
        offset, size = span(data)
        lines.append(f"static V {name}(void) {{ return vbytes(blob+{offset},{size}); }}")
    (work/"assets.h").write_text("\n".join(lines)+"\n")
    (work/"assets.bin").write_bytes(blob)
    (work/"assets.s").write_text('.section .rodata\n.global blob\n.hidden blob\nblob:\n.incbin "assets.bin"\n')
    return dict(files=len(files), resources=len(docs), manifest=sha256(manifest).hexdigest())


def linker():
    cmd = os.environ.get("BAIFAI_LLD") or shutil.which("ld.lld")
    if not cmd and sys.platform == "darwin":
        found = sorted(Path("/opt/homebrew/share/android-commandlinetools/ndk").glob(
            "*/toolchains/llvm/prebuilt/*/bin/ld.lld"))
        cmd = found[-1] if found else None
    require(cmd, "install LLVM LLD or set BAIFAI_LLD")
    return cmd


def link(work, arch):
    def run(*args):
        subprocess.run(args, cwd=work, check=True, timeout=180)

    clang = [os.environ.get("CLANG", "clang"), "--target="+arch+"-linux-gnu"]
    run(*clang, "-c", "assets.s", "-o", "assets.o")
    if arch == "aarch64":
        clang.append("-mno-outline-atomics")  # No compiler-rt helper for the shared budget.
    flags = ("-std=c11 -O2 -ffp-contract=off -ffreestanding -fno-builtin -fpie -fvisibility=hidden "
             "-fno-unwind-tables -fno-asynchronous-unwind-tables -fno-ident -nostdlib "
             "-Wall -Wextra -Werror -Wno-unused-function -ffunction-sections -fdata-sections "
             "-fstack-protector-strong -mstack-protector-guard=global").split()
    run(*clang, *flags, "-I.", "-c", HERE/"beacon.c", "-o", "beacon.o")
    exe = work/("beacon-"+arch)
    run(linker(), "-pie", "-static", "--no-dynamic-linker", "--no-undefined",
        "-z", "noexecstack", "-z", "now", "-z", "relro", "-z", "text", "--gc-sections",
        "-e", "_start", "beacon.o", "assets.o", "-o", exe)
    verify(exe, arch)
    return sha256(exe.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT) as temp:
        work = Path(temp)
        report = compile_guest(work)
        report.update(embed(args.bundle, work))
        arches = ["x86_64", "aarch64"]
        report["elf"] = {arch: link(work, arch) for arch in arches}
        for arch in arches:
            name = "beacon-" + arch
            (work/name).replace(OUT/name)
        (work/"linux.bf").replace(OUT/"linux.bf")
        (OUT/"report.json").write_text(json.dumps(report, indent=2)+"\n")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
