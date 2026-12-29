"""Run a recorded script, which names the former Rust command, with the one written in BAIFAI.

    without_rust.py SCRIPT ARGUMENTS...

The digests of these scripts are part of the recorded results (bench/scorecard.py, bench/os/replay.py), so they can't
be changed to choose the command themselves.
"""
import importlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
RUST, PURE = ROOT / "target/release/baifai", ROOT / "target/cli/baifai"


def replace(modules):
    """The scripts call the path CLI, BAIFAI or HOST, so it is found by its value."""
    for module in modules:
        for name, value in list(getattr(module, "__dict__", {}).items()):
            if isinstance(value, Path) and value == RUST and value is not RUST:
                setattr(module, name, PURE)


if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    script = ROOT / sys.argv[0]
    sys.path.insert(0, str(script.parent))
    recorded = importlib.import_module(script.stem)
    replace(list(sys.modules.values()))
    recorded.main()
