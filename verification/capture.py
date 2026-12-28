"""Run the passes of a compiler image one by one, as native code (lineage/capture.bfc). Test harness.

    python3 verification/capture.py COMPILER.bf INPUT.json OUT [--expand] [--same FILE.bf]

--same requires the output to be exactly the bytes of FILE.bf."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLI, NATIVE, RUNTIME = ROOT / "target/cli/baifai", ROOT / "target/dripstone/native", ROOT / "target/dripstone/native_rt.bf"
GUEST, LINKED, SOURCE = ROOT / "target/baifai/rebuilt.bf", ROOT / "target/cli/2/vm_host.bf", ROOT / "lineage/capture.bfc"
BUILT = ROOT / "target/capture"


def run(*args):
    done = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if done.returncode:
        raise ValueError((done.stdout + done.stderr)[-1500:])


def program(image):
    """The program for one image. Built once for the same image and tools."""
    parts = [Path(image), SOURCE, CLI, NATIVE, RUNTIME, GUEST, LINKED]
    for part in parts:
        if not part.exists():
            raise ValueError(f"{part} is missing. Run make rebuild on a Mac with Apple silicon")
    key = hashlib.sha256(b"".join(hashlib.sha256(part.read_bytes()).digest() for part in parts)).hexdigest()[:20]
    made = BUILT / key / "capture"
    if made.exists():
        return made
    BUILT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILT) as folder:
        temp = Path(folder) / "new"
        temp.mkdir()
        for part, name in ((image, "guest.bf"), (LINKED, "vm_host.bf"), (SOURCE, "capture.bfc")):
            shutil.copyfile(part, temp / name)
        run(CLI, "self-build", temp / "capture.bfc", temp / "capture.bf", "--compiler", GUEST, "--cross-check", "--json")
        run(NATIVE, "--allow", "fs.read,files", temp / "capture.bf", RUNTIME, temp / "capture")
        (temp / "capture").chmod(0o755)
        try:
            temp.rename(made.parent)
        except OSError:  # another process was faster
            if not made.exists():
                raise
    return made


def passes(image, source, out, expand=False):
    """Compile the JSON source with the image. Leaves source, parsed, linked and checked.json and output.bf in out, and returns output.bf."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    run(program(image), source, out, *(["--expand"] if expand else []))
    return (out / "output.bf").read_bytes()


if __name__ == "__main__":
    args = sys.argv[1:]
    same = args.pop(args.index("--same") + 1) if "--same" in args else None
    names = [a for a in args if not a.startswith("--")]
    if len(names) != 3:
        sys.exit(__doc__)
    try:
        built = passes(*names, expand="--expand" in args)
    except ValueError as error:
        sys.exit(f"capture: {error}")
    if same and built != Path(same).read_bytes():
        sys.exit(f"capture: {names[0]} builds something else than {same}")
    print(f"{names[0]} compiles {names[1]}: {len(built)} bytes, sha256 {hashlib.sha256(built).hexdigest()}")
