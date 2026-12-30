"""The contextual word match can also bind a value. Keep malformed blocks errors."""
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    command = Path(command).resolve()
    with tempfile.TemporaryDirectory(prefix="match-") as td:
        path = Path(td) / "local.b"
        image = Path(td) / "out.bf"

        def run(*args, code=0):
            r = subprocess.run([command, *args], cwd=td, capture_output=True, timeout=30,
                               env={"HOME": td, "LC_ALL": "C", "PATH": ""})
            if r.returncode != code or r.stderr:
                raise AssertionError(r)
            return r.stdout.decode()

        # The second pop depends on the first. Evaluating either twice or swapping
        # them changes the expected result, including the number of values left.
        path.write_text(r'''field(s)
  match = re.fullmatch(r"([a-z]+):([0-9]+)" s)
  if match: return match[1]
  return "-"
order(xs)
  match = xs.pop()
  match = 10 * match + xs.pop()
  match += len(xs)
  result = match
  return result
scale(match)
  return match * 3
increment(x)
  match = x
  match + 1
first(xs)
  match = xs
  match[0] = 3
  return match[0]
choose(x)
  match = match x
    1: 7
    else: 6
  match x
    1: match + 1
    else: match - 1
? field("ya:3") == "ya"
? field("ya:3!") == "-"
? order([1 2 3]) == 33
? scale(2) == 6
? increment(1) == 2
? first([2]) == 3
? choose(1) == 8
? choose(2) == 5
''')
        interpreted = run(path)
        compiled = json.loads(run("compile", path, image, "--json"))
        if (not compiled["success"] or not image.is_file() or
                any("8 of 8 tests pass" not in text for text in (interpreted, compiled["output"]))):
            raise AssertionError((interpreted, compiled))
        image.unlink()

        for program, message in (
            ("f(x)\n  match =\n  return x\n? f(1) == 1", "a value is missing"),
            ("f(x)\n  return match\n? f(0) == 0", "unknown name 'match'"),
            ("f(match x)\n  match x\n? f(0 1) == (0 1)", "with the cases below"),
            ("f(match x)\n  return match x\n? f(0 1) == (0 1)", "with the cases below"),
            ("f(x)\n  match = 2 = x\n  return match\n? f(1) == 2", "can't get a value"),
            ("match = 90\nf(x)\n  match = match + x\n  return match\n? f(1) == 91",
             "before it has a value"),
        ):
            path.write_text(program + "\n")
            refused = json.loads(run("compile", path, image, "--json", code=1))
            if (image.exists() or refused["success"] or refused["artifact_sha256"] or
                    message not in refused["diagnostics"][0]["message"]):
                raise AssertionError((program, refused))
