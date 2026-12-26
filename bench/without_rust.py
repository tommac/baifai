"""Run a recorded script with the baifai command written in BAIFAI, in a checkout without the Rust one.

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
    for module in modules:
        if getattr(module, "CLI", None) == RUST:
            module.CLI = PURE


if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    script = ROOT / sys.argv[0]
    sys.path.insert(0, str(script.parent))
    recorded = importlib.import_module(script.stem)
    replace(list(sys.modules.values()))
    recorded.main()
