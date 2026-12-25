"""Check that a build starts only from the two programs that toolchain/start.txt records.

Each case is a folder with this Makefile, empty sources, a stand-in for the download of a release and a record of it. The
stand-ins write their name down when they are run. First `make start` must refuse every download that differs from the
record. Then each goal must run the recorded stand-ins, and must run nothing once they are changed or missing.
"""
import hashlib
from pathlib import Path
import platform
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAKEFILE = ROOT / "Makefile"
SYSTEM = f"{platform.system()}-{platform.machine()}"
COMMAND, BACKEND = "baifai/bin/baifai", "baifai/baifai/native"
# Goals in a folder without Rust, then goals that name a starting program although the Rust source is there.
GOALS = ("", "rebuild", "zero", "guide", "download", "bootstrap", "start zero", "-k zero", "-i zero", "target/cli/1/ed25519.bf",
         "target/dripstone/native.bf", "target/dripstone/native")
NAMED = ("zero BAIFAI={start}/baifai/bin/baifai", "zero CLI_SEED=./target/start/baifai/bin/baifai",
         "target/dripstone/native NATIVE_SEED=target/start/baifai/baifai/native")


def program(name):
    return f"#!/bin/sh\necho '{name}' >> \"$RAN\"\nexit 1\n".encode()


GOOD = {COMMAND: program("command"), BACKEND: program("backend")}


def record(files):
    return "v9.9.9\n" + "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items())


def make(folder, *words):
    """The exit code, the stand-ins that ran, and what make said."""
    ran = folder / "ran"
    ran.write_text("")
    done = subprocess.run(["make", *words, f"START_FROM=file://{folder}/releases"], cwd=folder, capture_output=True, text=True,
                          timeout=60, env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "RAN": str(ran)})
    return done.returncode, set(ran.read_text().split()), done.stderr


def write(folder, files):
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o755)


def installed(folder):
    return {name: path.read_bytes() for name in GOOD if (path := folder / "target/start" / name).exists()}


def prepare(folder, files, pin):
    write(folder, {"Makefile": MAKEFILE.read_bytes(), "compiler/compiler.bf2.json": b"{}"})
    write(folder, {f"toolchain/{path.name}": b"" for path in (ROOT / "toolchain").glob("*.bfc")})
    if pin is not None:
        (folder / "toolchain/start.txt").write_text(pin)
    (folder / "releases/v9.9.9").mkdir(parents=True)
    if files is not None:
        write(folder / "files", files)
        with tarfile.open(folder / f"releases/v9.9.9/baifai-{SYSTEM}.tar.gz", "w:gz") as tar:
            tar.add(folder / "files/baifai", "baifai")


def downloads(root):
    other = {name: program("other") for name in GOOD}
    command, backend = {**GOOD, COMMAND: other[COMMAND]}, {**GOOD, BACKEND: other[BACKEND]}
    refused = {
        "another command": (command, record(GOOD)),
        "another backend": (backend, record(GOOD)),
        "a record of the command only": (backend, record({COMMAND: GOOD[COMMAND]})),
        "a record without digests": (command, "v9.9.9\n"),
        "no record": (GOOD, None),
        "no such release": (None, record(GOOD)),
        "a release without the backend": ({COMMAND: GOOD[COMMAND]}, record(GOOD)),
    }
    for name, (files, pin) in refused.items():
        folder = root / name.replace(" ", "-")
        prepare(folder, files, pin)
        code, ran, said = make(folder, "start")
        assert code and said and not ran and not installed(folder), f"accepted {name}"
    folder = root / "good"
    prepare(folder, GOOD, record(GOOD))
    for before in ({}, {BACKEND: other[BACKEND]}):  # nothing there, everything there, a changed program
        for _ in range(2):
            write(folder / "target/start", before)
            code, ran, said = make(folder, "start")
            assert code == 0 and not ran and installed(folder) == GOOD, said
    (folder / "toolchain/start.txt").write_text(record(command))
    assert make(folder, "start")[0], "took the programs of an older record"
    return len(refused) + 1


def goals(root):
    for number, goal in enumerate(GOALS + NAMED):
        folder = root / f"goal-{number}"
        prepare(folder, GOOD, record(GOOD))
        if goal in NAMED:
            write(folder, {"Cargo.toml": b""})
        assert make(folder, "start")[0] == 0
        words = goal.format(start=folder / "target/start").split()
        backend = words[:1] == ["target/dripstone/native"]
        built = ["target/baifai/compiler.bf", "target/baifai/rebuilt.bf"]
        built += ["target/dripstone/native.bf", "target/dripstone/native_rt.bf"] if backend else []
        write(folder, {name: b"built" for name in built})
        code, ran, said = make(folder, *words)
        assert ("backend" if backend else "command") in ran and ran <= {"command", "backend"}, f"make {goal}: ran {ran or 'nothing'}, so this case shows nothing\n{said}"
        for name in GOOD:
            for state in ("changed", "missing"):
                write(folder / "target/start", GOOD)
                path = folder / "target/start" / name
                if state == "changed":
                    path.write_bytes(program("changed"))
                else:
                    path.rename(folder / "taken-away")
                code, ran, said = make(folder, *words)
                assert code and not ran and "make start" in said, f"make {goal} with {name} {state}: ran {ran or 'nothing'}\n{said}"


def main():
    with tempfile.TemporaryDirectory() as root:
        root = Path(root).resolve()
        refused = downloads(root)
        goals(root)
    print(f"make start refuses {refused} wrong downloads and records, and {len(GOALS + NAMED)} goals run only recorded programs")


if __name__ == "__main__":
    main()
