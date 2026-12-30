"""A return shape does not identify the expression that produced it.

Run python3 -B tests/diagnostic_origin.py CLI GUEST [CROSS]. With CROSS,
compare the original slips mutation using the unchanged differential rules.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import digest, require
from slips import plain, programs

HEADER = """!bf2p origin
!rec P(x:I present:B y:I)
!rec Q(x:I y:I)
"""
NEGATIVE = {
    "parameter": "!fn omit(Q)->P\n  ret $0",
    "constructor": "!fn omit()->P\n  ret (mk Q 1 2)",
    "call": "!fn make()->Q\n  ret (mk Q 2 3)\n!fn omit()->P\n  ret (@make)",
    "binding": "!fn omit()->P\n  %v = (tup 1 2)\n  ret %v",
    "conditional": "!fn omit(B)->P\n  ret (if $0 (tup 1 2) (tup 3 4))",
    "nested": "!fn omit(I I)->P\n  ret (tup $0 (sadd $1 1))",
    "effect": "!fn omit()->P eff(io.out)\n  ret (tup 1 2)",
    "contract": "!fn omit(I)->P\n  pre > $0 0\n  ret (tup $0 1)",
    "record_value": "!rec Outer(left:Q flag:B right:I)\n!fn omit(Q I)->Outer\n  ret (tup $0 $1)",
}
POSITIVE = {
    "arguments": "!fn omit(I I)->P\n  ret (tup $0 $1)",
    "mixed": "!fn omit(I)->P\n  ret (tup $0 -2)",
}


def exercise(cli, guest, folder, cross=None):
    hashes = digest(cli), digest(guest)
    env = dict(os.environ, BAIFAI_COMPILER=str(guest))

    def refused(command, name, text, *flags):
        src, out = folder / name, folder / "x.bf"
        src.write_text(text)
        run = subprocess.run([command, "assemble", name, out.name, "--json", "--no-cache", *flags],
                             env=env, cwd=folder, timeout=120, capture_output=True, text=True)
        reply = json.loads(run.stdout)
        require(run.returncode == 1 and reply["success"] is False and reply["status"] == "invalid"
                and "proof_scope" not in reply and not out.exists() and src.read_text() == text, (name, reply))
        return reply

    original = "".join(programs()["n2.bfp"])
    require(original.count("!fn go(P Move)->P") == 1, "slips fixture changed")
    mutation = original.replace("!fn go(P Move)->P", "!fn go(Q Move)->P")
    actual = refused(cli, "n2.bfp", mutation, "--full")
    if cross:
        expected = refused(cross, "n2.bfp", mutation)
        require(plain(actual) == plain(expected), (actual, expected))
    require(any(d.get("alias") == "places" and d["code"] == "E_TYPE" for d in actual["diagnostics"]), actual)
    matched = [d for d in actual["diagnostics"] if d.get("alias") == "go" and d["code"] == "E_RETURN"]
    require(matched and all("record_gap" not in d["details"] and "missing" not in d["message"] for d in matched),
            matched)
    for key, source in {**NEGATIVE, **POSITIVE}.items():
        reply = refused(cli, key + ".bfp", HEADER + source + "\n", "--full")
        errors = [d for d in reply["diagnostics"] if d.get("alias") == "omit" and d["code"] == "E_RETURN"]
        require(errors, (key, reply))
        for error in errors:
            evidence = error["details"]
            require("expected" in evidence and "found" in evidence, error)
            if key in POSITIVE:
                require(evidence.get("record_gap") == dict(record="P", name="present", first=2, last=2), error)
            else:
                require("record_gap" not in evidence and "missing" not in error["message"], (key, error))
    require(hashes == (digest(cli), digest(guest)), "tools changed during field origin checks")
    return dict(cli_sha256=hashes[0], compiler_sha256=hashes[1], cross_sha256=digest(cross) if cross else None,
                mutation="go(Q Move)->P", direct=len(POSITIVE), indirect=len(NEGATIVE))


if __name__ == "__main__":
    cli, guest, *cross = (Path(p).resolve() for p in sys.argv[1:])
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(exercise(cli, guest, Path(tmp), *cross)))
