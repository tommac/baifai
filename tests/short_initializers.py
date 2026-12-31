"""Check that a typed initializer cannot pass a stale assertion by losing a write."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    command = Path(command).resolve()
    pair = "values = [3]\nalias = values\n"
    # The fifth field distinguishes an unsupported program from a failed assertion.
    cases = [
        ("append", pair + "alias.append(2)\n", "len(values)", (2, 1), True),
        ("other direction", pair + "values.append(2)\n", "len(alias)", (2, 1), True),
        ("item", pair + "alias[0] = 9\n", "values[0]", (9, 3), True),
        ("map", "values = {1:3}\nalias = values\nalias[1] = 9\n", "values[1]", (9, 3), True),
        ("rebound", pair + "alias = [4]\nalias.append(2)\n", "len(values)", (1, 2), True),
        ("distinct", "values = [3]\nalias = [3]\nalias.append(2)\n", "len(values)", (1, 2), True),
        ("order", "values = [3]\nearlier = len(values)\nvalues.append(2)\nlater = len(values)\n",
         "earlier * 10 + later", (12, 22), True),
        ("snapshot", "values = [3]\nold = values[0]\nvalues[0] = 9\n", "old", (3, 9), True),
        ("slice", "values = [3]\nother = values[:]\nvalues.append(2)\n", "len(other)", (1, 2), True),
        ("container", "values = [3]\nbox = [values]\nbox[0].append(2)\n", "len(values)", (2, 1), False),
        ("assigned", pair + "x = alias.append(2)\nentry() = len(values)\n", "entry()", (2, 1), False),
        ("helper", "def add(a):\n    a.append(2)\n" + pair + "x = add(alias)\n", "len(values)", (2, 1), False),
    ]
    with tempfile.TemporaryDirectory() as d:
        f, image = Path(d, "case.b"), Path(d, "result.bf")

        def run(*args):
            return subprocess.run([command, *args], cwd=d, stdin=subprocess.DEVNULL,
                                  env={"PATH": "", "HOME": d, "LC_ALL": "C"}, capture_output=True, timeout=40)

        for name, src, call, both, supported in cases:
            for wrong, value in enumerate(both):
                data = (src + f"? {call} == {value}\n").encode()
                f.write_bytes(data)
                plain = run(f.name)
                if plain.returncode != wrong or plain.stderr:
                    raise AssertionError((name, value, plain))
                # Send both values through the checker. Also try saving the wrong answer.
                commands = [("check", f.name)]
                if wrong:
                    commands.append(("compile", f.name, image.name))
                for args in commands:
                    p = run(*args, "--json")
                    r = json.loads(p.stdout)
                    if p.stderr or r["source_sha256"] != hashlib.sha256(data).hexdigest() or r["mode"] != "typed":
                        raise AssertionError((name, value, p))
                    if image.exists() or f.read_bytes() != data:
                        raise AssertionError((name, value, args, "unexpected write"))
                    if not wrong and supported:
                        if (p.returncode or not r["success"] or r["status"] != "complete" or
                                r["written"] != {"status": "passed", "assertions": 1} or
                                r["exploration"]["status"] != "complete" or not r["artifact_sha256"]):
                            raise AssertionError((name, value, args, r))
                    else:
                        code = "E_SHORT_TEST" if supported else "E_SHORT_LOWER"
                        if (p.returncode != 1 or r["success"] or r["status"] != "failed" or r["artifact_sha256"] or
                                r["diagnostics"][0]["code"] != code or
                                r["written"]["status"] != ("failed" if supported else "not_run")):
                            raise AssertionError((name, value, args, r))
    print(f"{len(cases)} paired initializer checks and refused writes")
