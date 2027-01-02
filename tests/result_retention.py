"""Guest-built development command for the three self-compilation comparisons.

The normal command independently builds, proves and runs the result images.
Only the fresh compiler-as-compiler replay uses this second command. Neither
interpreter is installed or given credit for the other's execution.
"""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess

from guarantees import digest, require
import retention_gc as gc

TOOLS = gc.ROOT / "toolchain"
PATCH = gc.PATCH / "list-push.bfc.inc"
FIXTURE = Path(__file__).with_name("retained_lists.bfc")
BASE = "fcac1c54b523c6a5be91dbe98711fb010c15e543c758f2102a3b159e89feaa34"
UPDATED = "0d81976e07037e91543fb828c2014ccd83e3e5d7f721866f04145dc4c021720a"
OLD = """(sl (@get_val_slot (.0 st1) (>>> (.1 rx) 1)))
                (rv (@vm_mk_list st1 (.1 sl) (.3 sl) (list_push (.6 sl) (.1 rv0)))))"""
MODULES = ("assembler bf2p bindgen_app cli_core compact compiler ed25519 evolve guide part").split()
IMAGES = {
    "vm_host": "58c81c04196ce5d68e05bc9162256a0effe3292faa87c800d4c7c4972d90cee3",
    "verifier": "ccd545fefdb694b16468f9aba503e625138c97aea3f4d729e9f1fbf9c8cffc32",
    "why": "b83514849b77a0d1c3c6f13ad058d73e954760c8c72ba63c7da77ce5b3313fb5",
    "driver": "e526376c41f20d96de1be0a81ce1a52a6115a7b9bfa703a72ae48400537a636d",
}
COSTS = {28: (132272626, 8215141), 29: (132304688, 8723592), 31: (132475510, 9118609)}


def inputs():
    return [Path(__file__), PATCH, FIXTURE, TOOLS/"vm_host.bfc", TOOLS/"why.bfc", *gc.inputs()]


def invoke(cli, *args, bad=False, compiler=None):
    # Direct python runs need the same compiler as the Makefile exports.
    env = None if compiler is None else dict(os.environ, BAIFAI_COMPILER=str(compiler))
    p = subprocess.run([cli, *args, "--json", "--full"], env=env, capture_output=True,
                       text=True, timeout=300)
    require(p.returncode == int(bad), (args, p.stdout[:300], p.stderr[:160]))
    v = json.loads(p.stdout)
    require(v["success"] is (not bad) and not v.get("partial") and not v.get("omitted"), args)
    return v


def exercise(cli, alt, guest, folder):
    require(digest(FIXTURE) == "78bbd96a53b45019189d402cd292f1e0a13fca2271342df0466a2207a156e4ae",
            "different append fixture")
    total = folder/"lists-total.bf"
    proof = invoke(cli, "build-total", FIXTURE, total, compiler=guest)
    require(proof["total_proven"] and proof["guest"]["compiler_sha256"] == digest(guest)
            and proof["guest"]["sha256"] == "25f693c3e916be7ad669c2e3dd1eef6dda62a9dce91d1551808df4c1a045ada1",
            "append fixture lacks exact result proofs")
    invoke(cli, "check", total, "--strict-total", compiler=guest)
    for key, decl, old, new in [
        ("correct", "", "", ""),
        ("parent", "plain", "  (list_push $0 $2)", "  (list_push $1 $2)"),
        ("item", "plain", "  (list_push $0 $2)", "  (list_push $0 $3)"),
        ("tuple", "pairs", "  (tup (list_len $0) (list_push $0 (tup $1 $2)))",
                           "  (tup (list_len $0) (list_push $0 (tup $2 $1)))"),
    ]:
        source, image = folder/(key+".bfc"), folder/(key+".bf")
        shutil.copyfile(FIXTURE, source)
        if decl:
            subprocess.run([cli,"put",source,decl,old,new], check=True, capture_output=True, timeout=45)
            require(source.read_text() == FIXTURE.read_text().replace(old,new), "edited the oracle")
        build = invoke(cli,"self-build",source,image,"--compiler",guest,"--cross-check")
        require(build["cross_checked"] and build["sha256"] == digest(image)
                and build["compiler_sha256"] == digest(guest), "wrong append program")
        original, replay = [invoke(exe,"run",image,"--no-cache",bad=bool(decl)) for exe in (cli,alt)]
        require(original == replay and len(replay["tests"]) == 2, "changed witness, value or cost")
        errors = [t["diagnostic"] for t in replay["tests"] if t["status"] != "passed"]
        require([(e["alias"],e["code"]) for e in errors] == ([(decl,"E_POSTCONDITION")] if decl else []),
                "wrong append failure")


def build(cli, guest, folder):
    folder.mkdir()
    stage = cli.parent / "2"
    linux = platform.system() == "Linux"
    backend = gc.ROOT / ("target/linux/native" if linux else "target/dripstone/native")
    parts = [stage/(name+".bf") for name in MODULES] + [stage/"driver.bfc"]
    sources = [*inputs(), cli, guest, backend, *parts, TOOLS/"verifier.bfc"]
    if linux:
        sources.append(TOOLS/"native_linux.bfc")
    pins = list(map(digest,sources))
    require(digest(guest) == gc.GUEST == digest(stage/"compiler.bf") and digest(TOOLS/"vm_host.bfc") == BASE,
            "wrong starting VM or compiler")
    for f in parts:
        shutil.copyfile(f,folder/f.name)
    vm = folder/"vm_host.bfc"
    shutil.copyfile(TOOLS/"vm_host.bfc", vm)
    subprocess.run([cli,"put",vm,"vm_exec_inst",OLD,PATCH.read_text().rstrip("\n")],
                   check=True,capture_output=True,timeout=60)
    require(digest(vm) == UPDATED, "different list sharing rule")

    def compile_part(source, dest):
        p = invoke(cli,"self-build",source,dest,"--compiler",guest,"--max-steps","9000000000")
        require(p["cross_checked"] and p["compiler_sha256"] == gc.GUEST
                and p["source_sha256"] == digest(source) and p["sha256"] == digest(dest),
                ("guest build mismatch", source))

    for name, image in IMAGES.items():
        source = (folder if name in ("driver","vm_host") else TOOLS)/(name+".bfc")
        dest = folder/(name+".bf")
        compile_part(source,dest)
        require(digest(dest) == image, ("unreviewed guest component", name, digest(dest)))
    collector = gc.test(cli,guest,folder)
    runtime = folder/"native_rt.bf"
    if linux:
        runtime = folder/"native_linux.bf"
        compile_part(TOOLS/"native_linux.bfc",runtime)
    alt = folder/"replay"
    subprocess.run([backend,"--allow","fs.read,rand,files",folder/"driver.bf",runtime,alt],
                   check=True, capture_output=True, timeout=240)
    alt.chmod(0o700)
    stamp = digest(alt)
    exercise(cli,alt,guest,folder)
    require(list(map(digest,sources)) == pins and digest(vm) == UPDATED and stamp == digest(alt)
            and all(digest(folder/(k+".bf")) == h for k,h in IMAGES.items())
            and digest(folder/"native_rt.bf") == gc.IMAGE, "changed development command")
    return alt, dict(cli_sha256=stamp, backend_sha256=digest(backend), runtime_sha256=digest(runtime),
                     collector=collector, images=IMAGES, vm_source=UPDATED, controls=3,
                     complete_vm_refinement="unproven", installed=False)
