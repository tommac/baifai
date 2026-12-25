"""Check that a build starts only from the two programs that toolchain/start.txt records (`make start`).

Each case is a folder with this Makefile, no Cargo.toml, a stand-in for the download of a release and a record of it. The
programs are never run here, so any bytes will do.
"""
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import tempfile

MAKEFILE = Path(__file__).resolve().parents[1] / "Makefile"
SYSTEM = f"{platform.system()}-{platform.machine()}"
COMMAND, BACKEND = "baifai/bin/baifai", "baifai/baifai/native"
GOOD = {COMMAND: b"the command", BACKEND: b"the backend"}


def record(files):
    return "v9.9.9\n" + "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items())


def start(folder):
    """The programs that `make start` accepts, or None and what it said."""
    done = subprocess.run(["make", "start", f"START_FROM=file://{folder}/releases"], cwd=folder, capture_output=True, text=True,
                          timeout=60)
    installed = {name: path.read_bytes() for name in GOOD if (path := folder / "target/start" / name).exists()}
    return (installed if done.returncode == 0 else None), installed, done.stderr


def prepare(folder, files, pin):
    folder.mkdir()
    (folder / "Makefile").write_bytes(MAKEFILE.read_bytes())
    (folder / "toolchain").mkdir()
    if pin is not None:
        (folder / "toolchain/start.txt").write_text(pin)
    (folder / "releases/v9.9.9").mkdir(parents=True)
    if files is not None:
        for name, data in files.items():
            (folder / "files" / name).parent.mkdir(parents=True, exist_ok=True)
            (folder / "files" / name).write_bytes(data)
        with tarfile.open(folder / f"releases/v9.9.9/baifai-{SYSTEM}.tar.gz", "w:gz") as tar:
            tar.add(folder / "files/baifai", "baifai")


def main():
    bad_command, bad_backend = {**GOOD, COMMAND: b"another command"}, {**GOOD, BACKEND: b"another backend"}
    refused = {
        "another command": (bad_command, record(GOOD)),
        "another backend": (bad_backend, record(GOOD)),
        "a record of the command only": (bad_backend, record({COMMAND: GOOD[COMMAND]})),
        "a record without digests": (bad_command, "v9.9.9\n"),
        "no record": (GOOD, None),
        "no such release": (None, record(GOOD)),
        "a release without the backend": ({COMMAND: GOOD[COMMAND]}, record(GOOD)),
    }
    with tempfile.TemporaryDirectory() as root:
        for name, (files, pin) in refused.items():
            folder = Path(root).resolve() / name.replace(" ", "-")
            prepare(folder, files, pin)
            accepted, installed, said = start(folder)
            assert accepted is None and not installed and said, f"accepted {name}"
        folder = Path(root).resolve() / "good"
        prepare(folder, GOOD, record(GOOD))
        for _ in range(2):
            accepted, _, said = start(folder)
            assert accepted == GOOD, said
        backend = folder / "target/start" / BACKEND
        backend.write_bytes(b"changed later")
        assert start(folder)[0] is None, "accepted a program changed after the download"
        backend.write_bytes(GOOD[BACKEND])
        assert start(folder)[0] == GOOD
        pin = folder / "toolchain/start.txt"
        pin.write_text(record(bad_command))
        later = pin.stat().st_mtime + 5
        os.utime(pin, (later, later))
        assert start(folder)[0] is None, "accepted the programs of an older record"
    print(f"make start: takes the recorded programs and refuses {len(refused) + 2} others")


if __name__ == "__main__":
    main()
