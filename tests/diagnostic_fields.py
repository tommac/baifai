"""Only a declared result with a one-field structural gap can name a missing field.

Run python3 -B tests/diagnostic_fields.py target/cli/baifai target/baifai/rebuilt.bf.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from diagnostic_baseline import record
from guarantees import digest, require

MIXED = """!bf2p mixed
!rec Item(id:I active:B total:I)
!rec Other(a:I b:B c:I)
!fn first()->Item
  ret (tup true 1)
!fn last()->Item
  ret (tup 1 true)
!fn middle()->Item
  ret (tup 1 2)
!fn unrelated()->(* I B I)
  ret (tup 1 4)
!fn changed()->Item
  ret (tup 1 2 3)
!fn several()->Item
  ret (tup true true)
!fn other()->Other
  ret (tup 1 5)
"""


def exercise(cli, guest, folder):
    hashes = digest(cli), digest(guest)
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))
    src, output = folder / "orders.bfp", folder / "orders.bf"

    def refused(text, *command):
        src.write_text(text)
        proc = subprocess.run([cli, *command, "--json", "--full"], env=env, timeout=30, capture_output=True)
        report = json.loads(proc.stdout)
        require(proc.returncode == 1 and not report["success"] and "proof_scope" not in report
                and not output.exists() and src.read_text() == text, report)
        errors = report["diagnostics"]
        for err in errors:
            require(err["code"] == "E_RETURN" and err["severity"] == "error"
                    and err["coord"] == {"block": 0, "op": "ret", "region": "body"}
                    and "node_id" in err and {"expected", "found", "in_scope"} <= err["details"].keys(), err)
        require(len(errors) == len({e["alias"] for e in errors}), errors)
        return {e["alias"]: e for e in errors}

    for cmd in [("build-total", src, output), ("assemble", src, output),
                ("self-build", src, output, "--compiler", guest, "--cross-check")]:
        for index, gap in [(6, dict(record="Order", first=7, last=7, name="paid")),
                           (2, dict(record="Order", first=1, last=6))]:
            errors = refused(record(index), *cmd)
            require(set(errors) == {f"build{i}" for i in range(6)}, errors)
            for error in errors.values():
                require(error["details"].get("record_gap") == gap, error)
                if index == 6:
                    require("Order.paid" in error["message"], error)
                else:
                    require("1..6" in error["message"] and "Order." not in error["message"], error)

    errors = refused(MIXED, "build-total", src, output)
    expected = {"first": ("Item", 1, "id"), "middle": ("Item", 2, "active"),
                "last": ("Item", 3, "total"), "other": ("Other", 2, "b")}
    require(set(errors) == set(expected) | {"changed", "unrelated", "several"}, errors)
    for alias, err in errors.items():
        if alias in expected:
            rec, place, field = expected[alias]
            require(err["details"].get("record_gap") == dict(record=rec, first=place, last=place, name=field)
                    and rec + "." + field in err["message"], err)
        else:
            require("record_gap" not in err["details"] and "missing" not in err["message"], err)
    require(hashes == (digest(cli), digest(guest)), "toolchain changed during diagnostics")
    return dict(cli_sha256=hashes[0], compiler_sha256=hashes[1], unique=22, ambiguous=18, unrelated=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
