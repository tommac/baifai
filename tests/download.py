"""Check a ready-made download (`make download`) the way a newcomer meets it.

    download.py --part TRANSCRIPT ARCHIVE...

Each archive is unpacked in an empty folder outside the repository. On a system that can run it, the commands of its
README run word for word, with only the system's own commands on the search path and an empty home folder. The strict
gate has to refuse a program that can crash and one that fails its test, and a linked command has to work. Each system
reads its memory in its own way, so a program that fills it has to be stopped, and a deep type may need only a little.
Every archive, also one for another system, must hold only the expected files, owned by root, without a trace of the
folder it was built in. The one for macOS on ARM64 also has the backend. If toolchain/start.txt records this version, its
two programs must be the recorded ones, because a build from source starts with them. The unpacked command has to repeat
every session of tests/part.txt, which TRANSCRIPT (tests/transcript.bfc, built for this system) replays, because the guide
tells agents to work on single functions with `part` and `put`, and 2.2.0 had them only on Macs with Apple silicon.
"""
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

import short_standalone

FILES = {"baifai/" + name for name in
         ("GUIDE.md", "LICENSE", "LICENSES.txt", "README.md", "baifai/compiler.bf", "bin/baifai", "hello.bfc")}
WITH_BACKEND = "Darwin-arm64"  # a build from source starts on this system
ROOT = Path(__file__).resolve().parents[1]
HERE = f"{platform.system()}-{platform.machine()}"
CRASHES = "!bf2 crash\nfn half(I I)->I:(div $0 $1)\ntest six:(assert (eq (@half 6 2) 3))\n"
WRONG = "!bf2 wrong\nfn same(I)->I:$0\ntest six:(assert (eq (@same 6) 7))\n"
FILLS = """!bf2 fills
fn twice(S I)->S:(str_concat $0 $0)
fn next(I I)->I:(wadd $0 $1)
test t:(let ((text (fold (range 0 28) "a" @twice)))
  (assert (> (+ (fold (range 0 1000000) 0 @next) (str_len text)) 0)))
"""
DEEP = f"!bf2 deep\nfn same({'[' * 32}I{']' * 32})->I:1\n"


def need(ok, message):
    if not ok:
        raise SystemExit(f"download.py: {message}")


def recorded(files):
    """A build may start only from the programs that toolchain/start.txt records (`make start`)."""
    pin = ROOT / "toolchain/start.txt"
    version = "v" + re.search(r'VERSION\(\)->S:"(.*?)"', (ROOT / "toolchain/driver.bfc").read_text())[1]
    lines = pin.read_text().splitlines() if pin.exists() else [""]
    if lines[0] != version:
        print(f"toolchain/start.txt does not record {version}, so the two programs were not compared.")
        return
    found = [f"{hashlib.sha256(files[name]).hexdigest()}  {name}" for name in ("baifai/bin/baifai", "baifai/baifai/native")]
    need(lines[1:] == found, f"the programs are not those that toolchain/start.txt records for {version}: {found}")


def contents(archive):
    with tarfile.open(archive) as tar:
        members = tar.getmembers()
        files = {m.name: tar.extractfile(m).read() for m in members if m.isfile()}
    backend = WITH_BACKEND in archive.name
    wanted = FILES | ({"baifai/baifai/native"} if backend else set())
    need(set(files) == wanted, f"unexpected files: {sorted(set(files) ^ wanted)}")
    need(all(m.isfile() or m.isdir() for m in members), "a link in the archive")
    need(all((m.uid, m.gid) == (0, 0) and m.uname in ("", "root") and m.gname in ("", "root", "wheel") for m in members),
         "a file that names its builder as the owner")
    need(all(m.mode & 0o022 == 0 for m in members), "a file that others may change")
    home = str(Path.home()).encode()
    for name, data in files.items():
        need(home not in data, f"{name} names the home folder of the builder")
    need(b"/rustc/" not in files["baifai/bin/baifai"], "the command is not the one written in BAIFAI")
    if backend:
        recorded(files)
    if "Linux" in archive.name:
        need(files["baifai/bin/baifai"][:4] == b"\x7fELF" and b"/ld-" not in files["baifai/bin/baifai"][:4096],
             "the Linux command needs a system library")
    return files


def use(archive, folder, replay):
    home = folder / "home"
    home.mkdir()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LC_ALL": "C"}

    def run(script, ok=True):
        done = subprocess.run(["/bin/sh", "-ec", script], cwd=folder, env=env, capture_output=True, text=True, timeout=120)
        need((done.returncode == 0) == ok, f"{script!r} ended with {done.returncode}:\n{done.stdout}{done.stderr}")
        return done.stdout

    subprocess.run(["tar", "xzf", archive.resolve()], cwd=folder, check=True)
    blocks = re.findall(r"^```sh\n(.*?)^```", (folder / "baifai/README.md").read_text(), re.M | re.S)
    need(blocks, "the README has no commands")
    for block in blocks:
        need("Hello, BAIFAI" in run(block), "the first program does not greet")
    (folder / "crash.bfc").write_text(CRASHES)
    (folder / "wrong.bfc").write_text(WRONG)
    (folder / "same.bfc").write_text(WRONG.replace("7", "6"))
    (folder / "links").mkdir()
    (folder / "links/baifai").symlink_to("../baifai/bin/baifai")
    env["PATH"] = f"{folder}/links:{env['PATH']}"
    short_standalone.check(folder / "baifai/bin/baifai")
    for name, code in (("crash", "E_DIV_ZERO"), ("wrong", "E_TEST_ASSERT")):
        reply = run(f"baifai build-total {name}.bfc {name}.bf --json", ok=False)
        need(code in reply and not (folder / f"{name}.bf").exists(), f"{name}.bfc was not refused with {code}:\n{reply}")
    need("greet" in run("baifai verify hello.bf --json"), "no certificate for the first program")
    run("baifai build-total same.bfc same.bf && baifai faults same.bf --json")
    run("baifai schema --guide core")
    (folder / "fills.bfc").write_text(FILLS)
    (folder / "deep.bfc").write_text(DEEP)
    run("baifai assemble fills.bfc fills.bf")
    reply = run("BAIFAI_MAX_MEMORY=100 baifai run fills.bf --max-steps 100000000 --json", ok=False)
    need("E_RESOURCE" in reply and "memory exceeded 100 MiB" in reply, f"a full memory did not stop the program:\n{reply}")
    run("BAIFAI_MAX_MEMORY=100 baifai build-total deep.bfc deep.bf")
    # The replayer keeps each session's folder beside itself, so it runs from a copy here, with the compiler of the download.
    shutil.copy(ROOT / "tests/part.txt", folder / "part.txt")
    shutil.copy(replay, folder / "replay")
    run(f"./replay part.txt -- {folder}/baifai/bin/baifai")


def main():
    args = sys.argv[1:]
    need(args[:1] == ["--part"] and len(args) > 2, "download.py --part TRANSCRIPT ARCHIVE...")
    replay = Path(args[1]).resolve()
    for archive in map(Path, args[2:]):
        files = contents(archive)
        ran = HERE in archive.name
        if ran:
            need(replay.is_file(), f"no replayer for tests/part.txt at {replay}")
            with tempfile.TemporaryDirectory() as folder:
                use(archive, Path(folder).resolve(), replay)
        print(f"{archive.name}: {archive.stat().st_size:,} bytes, command {len(files['baifai/bin/baifai']):,}. "
              + ("The README's commands work, and so do part and put." if ran else f"Not run, because this system is {HERE}."))


if __name__ == "__main__":
    main()
