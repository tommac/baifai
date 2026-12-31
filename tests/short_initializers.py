"""Check that a typed initializer cannot pass a stale assertion by losing a write."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    command = Path(command).resolve()
    class_bodies(command)
    eager_steps(command)
    observation_order(command)
    observation_bindings(command)
    pair = "values = [3]\nalias = values\n"
    # The fifth field distinguishes an unsupported program from a failed assertion.
    nested, inside = "a = [[3]]\n", "b[0].append(2)\n"
    header = "a = [3]\ndef size():\n    return len(a)\n"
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
        ("early", header + "n = size()\na.append(9)\n", "n", (1, 2), False),
        ("later", header + "a.append(9)\nn = size()\n", "n", (2, 1), True),
        ("separate", header + "b = [7]\nn = size()\nb.append(9)\n", "n", (1, 2), True),
        ("local", "a = [3]\ndef size():\n    a = [7]\n    return len(a)\nn = size()\na.append(9)\n",
         "n", (1, 2), True),
        ("nested call", "a = [3]\ndef pick():\n    return a\ndef size():\n    return len(pick())\nn = size()\na.append(9)\n",
         "n", (1, 2), False),
        ("outer only", nested + "b = a[:]\nb.append([9])\n", "len(a)", (1, 2), True),
        ("replace slot", nested + "b = a[:]\nb[0] = [9]\n", "a[0][0]", (3, 9), True),
        ("shared slice", nested + "b = a[:]\n" + inside, "len(a[0])", (2, 1), False),
        ("shared sum", nested + "b = a + [[4]]\n" + inside, "len(a[0])", (2, 1), False),
        ("shared copy", nested + "b = list(a)\n" + inside, "len(a[0])", (2, 1), False),
        ("shared map", "a = {1: [3]}\nb = a.copy()\nb[1].append(2)\n", "len(a[1])", (2, 1), False),
        ("in branch", nested + "if True:\n    b = a[:]\n" + inside, "len(a[0])", (2, 1), False),
        ("in loop", nested + "for i in [1]:\n    b = list(a)\n" + inside, "len(a[0])", (2, 1), False),
        ("captured", nested + "def pick():\n    return a[:]\nb = pick()\n" + inside, "len(a[0])", (2, 1), False),
        ("forwarded", nested + "def pick():\n    return grab()\ndef grab():\n    return a\nb = pick()\n" + inside,
         "len(a[0])", (2, 1), False),
        ("independent", "def make():\n    return [3]\nb = make()\nb.append(7)\n", "len(b)", (2, 1), True),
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
                        if name in ("captured", "forwarded", "early", "nested call") and "a helper in a shared initializer" not in r["diagnostics"][0]["message"]:
                            raise AssertionError((name, value, args, "lost the reason for refusal", r))
    print(f"{len(cases)} paired initializer checks and refused writes")


def class_bodies(command):
    # The short interpreter executes a body even if nobody constructs an instance.
    with tempfile.TemporaryDirectory() as d:
        src, image = Path(d, "case.b"), Path(d, "result.bf")
        def run(*args):
            return subprocess.run([command, *args], cwd=d, stdin=subprocess.DEVNULL,
                                  env={"PATH": "", "HOME": d, "LC_ALL": "C"}, capture_output=True, timeout=40)

        for text, plain, line in [
            ("xs=[1]\nclass A: xs.append(2)\n? len(xs)==1", 1, 2),
            ("xs=[1]\nclass A: xs.append(2)\n? len(xs)==2", 0, 2),
            ("class A: 1 // 0\n? 1==1", 1, 1),
            ("class A: assert False\n? 1==1", 1, 1),
            ("class A(ValueError): raise ValueError()\n? 1==1", 1, 1),
            ("class A\n  x=1 // 0\n? 1==1", 1, 1),
            ("outer()\n  class A: 1 // 0\n  4\n? outer()==4", 1, 2),
            ("class A: pass\nclass B: pass\n? 1==1", 0, 1),
            ("class(x) = x+2\n? class(0)==2", 0, 0),
            ("class = 2\n? class==2", 0, 0),
            ('# class A: pass\ns="class A: 1 // 0"\n? s=="class A: 1 // 0"', 0, 0),
        ]:
            raw = (text + "\n").encode()
            src.write_bytes(raw)
            if run(src.name).returncode != plain:
                raise AssertionError(("class body in plain mode", text))
            for args in [("check", src.name), ("compile", src.name, image.name)]:
                p = run(*args, "--json")
                r = json.loads(p.stdout)
                if (src.read_bytes() != raw or p.stderr or r["source_sha256"] != hashlib.sha256(raw).hexdigest()
                        or r["mode"] != "typed" or image.exists() != (not line and args[0] == "compile")):
                    raise AssertionError((text, args, p))
                if line:
                    ds = r["diagnostics"]
                    if (p.returncode != 1 or r["success"] or r["artifact_sha256"] or r["written"]["status"] != "not_run"
                            or r["status"] != "failed" or len(ds) != 1 or ds[0]["code"] != "E_SHORT_LOWER"
                            or ds[0]["line"] != line or "class body execution" not in ds[0]["message"]):
                        raise AssertionError(("ignored class", text, args, r))
                elif (p.returncode or not r["success"] or r["written"] != {"status": "passed", "assertions": 1}
                      or not r["artifact_sha256"] or (image.exists() and hashlib.sha256(image.read_bytes()).hexdigest() != r["artifact_sha256"])):
                    raise AssertionError(("ordinary name or text", text, args, r))
            if image.exists():
                image.unlink()


def eager_steps(command):
    # An ignored result can still fail. A later assertion expecting a failure
    # must never be able to consume a failure raised by an initializer.
    with tempfile.TemporaryDirectory() as d:
        src, image = Path(d, "case.b"), Path(d, "result.bf")
        for body, requirement, expected in [
            ("assert False", "1==1", "lower"),
            ("need False", "1==1", "lower"),
            ("raise ValueError()", "1==1", "lower"),
            ('fail "no"', "1==1", "lower"),
            ("xs=[1]\ndel xs[0]", "len(xs)==1", "lower"),
            ("a=1; assert False", "a==1", "lower"),
            ("try:\n  raise ValueError()\nfinally:\n  pass", "1==1", "lower"),
            ("x=1//0", "1==1", "failed"),
            ("x=1//0", "(1//0) fails", "failed"),
            ("f()=1//0\nx=f()", "1==1", "failed"),
            ("x=1\nx+=1//0", "1==1", "failed"),
            ("x=1\nx=1//0", "1==1", "failed"),
            ("if True: assert False", "1==1", "failed"),
            ("x=2", "x==2", "passed"),
            ("x=2", "", "absent"),
            ("assert(x)=x+2", "assert(0)==2", "passed"),
            ("raise(x)=x+2", "raise(0)==2", "passed"),
        ]:
            raw = (body + "\n" + (f"? {requirement}\n" if requirement else "")).encode()
            src.write_bytes(raw)
            success = expected in ("passed", "absent")
            for args in [(src.name,), ("check", src.name, "--json"), ("compile", src.name, image.name, "--json")]:
                p = subprocess.run([command, *args], cwd=d, stdin=subprocess.DEVNULL, capture_output=True,
                                   env={"PATH": "", "HOME": d, "LC_ALL": "C"}, timeout=40)
                if p.returncode != int(not success) or src.read_bytes() != raw:
                    raise AssertionError((body, args, p))
                if len(args) == 1:
                    continue
                r = json.loads(p.stdout)
                if (p.stderr or r["source_sha256"] != hashlib.sha256(raw).hexdigest() or r["mode"] != "typed"
                        or r["success"] is not success or bool(r["artifact_sha256"]) is not success
                        or image.exists() != (success and args[0] == "compile")):
                    raise AssertionError((body, args, r))
                if expected == "lower":
                    if r["written"]["status"] != "not_run" or r["diagnostics"][0]["code"] != "E_SHORT_LOWER":
                        raise AssertionError((body, args, r))
                elif (r["written"]["status"] != expected or r["written"]["assertions"] != int(bool(requirement))
                      or (not success and r["diagnostics"][0]["code"] != "E_SHORT_TEST")):
                    raise AssertionError((body, args, r))
                if image.exists():
                    if hashlib.sha256(image.read_bytes()).hexdigest() != r["artifact_sha256"]:
                        raise AssertionError((body, args, "wrong artifact"))
                    image.unlink()


def observation_order(command):
    with tempfile.TemporaryDirectory() as d:
        src, image = Path(d, "case.b"), Path(d, "result.bf")
        for text, line in [
            ("xs=[1]\n? len(xs)==2\nxs.append(2)", 3),
            ("xs=[1]\n? len(xs)==1\nxs.append(2)", 3),
            ("xs=[1]\nshow len(xs)\nxs.append(2)\nshow len(xs)", 3),
            ("if True: return True\ny=1//0\n? 1==1", 1),
            ("x=2\nf(z)=z+x", 0),
        ]:
            raw = (text + "\n").encode()
            src.write_bytes(raw)
            for args in [("check", src.name), ("compile", src.name, image.name)]:
                p = subprocess.run([command, *args, "--json"], cwd=d, stdin=subprocess.DEVNULL, capture_output=True,
                                   env={"PATH": "", "HOME": d, "LC_ALL": "C"}, timeout=40)
                r = json.loads(p.stdout)
                if (p.stderr or src.read_bytes() != raw or r["source_sha256"] != hashlib.sha256(raw).hexdigest()
                        or image.exists() != (not line and args[0] == "compile")):
                    raise AssertionError((text, args, p))
                if line:
                    ds = r["diagnostics"]
                    if (p.returncode != 1 or r["success"] or r["artifact_sha256"] or len(ds) != 1
                            or ds[0]["code"] != "E_SHORT_LOWER" or ds[0]["line"] != line or r["written"]["status"] != "not_run"):
                        raise AssertionError(("moved observation", text, args, r))
                else:
                    if (p.returncode or not r["success"] or r["written"] != {"status": "absent", "assertions": 0}
                            or (args[0] == "check" and not any("f(" in s for s in r["generated"]))
                            or (image.exists() and hashlib.sha256(image.read_bytes()).hexdigest() != r["artifact_sha256"])):
                        raise AssertionError(("lost generated calls", text, args, r))


def observation_bindings(command):
    with tempfile.TemporaryDirectory() as d:
        src, image = Path(d, "case.b"), Path(d, "result.bf")
        for text, code in [
            ('? 1==1\nev=[(0 "in" "A") (6 "out" "B")]\n? len(ev)==2', ""),
            ('? 1==1\nev=[(0 "in" "A") (6 "out" "B")]\n? len(ev)==1', "E_SHORT_TEST"),
            ("x=2\n? x==2\nx=3", "E_SHORT_LOWER"),
            ("? x==2\nx=2", "E_SHORT_LOWER"),
            ("? f()==2\nx=2\nf()=x", "E_SHORT_LOWER"),
            ("? 1==1\nx=1//0", "E_SHORT_LOWER"),
            ("a=[1]\n? len(a)==1\nb=a", "E_SHORT_LOWER"),
            ('? "{v}"=="1"\nv=1', "E_SHORT_LOWER"),
            ('? f(1)=="1"\nv=1\nf(x)="{v}"', "E_SHORT_LOWER"),
            ('? 1==1\nv="{w}"\nw=2\n? v=="2"', "E_SHORT_LOWER"),
            ('show "{v}"\nv=1\nshow "{v}"', "E_SHORT_LOWER"),
            ('v="{w}"\nw=2\n? v=="2"', "E_SHORT_LOWER"),
            ('v=f(1)\nw=2\nf(x)="{w}"\n? v=="2"', "E_SHORT_LOWER"),
            ('v=f(1)\nw=2\nf(x)=w\n? v==2', "E_SHORT_LOWER"),
            ('x=1\nv="{x}"\nx=2\n? v=="2"', "E_SHORT_LOWER"),
            ('v=f(1)\nw=2\nf(x)=g(x)\ng(y)=w\n? v==2', "E_SHORT_LOWER"),
            ('v=w\nw=2\n? v==2', "E_SHORT_LOWER"),
            ('w=2\nv="{w}"\n? v=="2"\n? w==2', ""),
            ('w=2\nv=f(1)\nf(x)=w\n? v==2\n? w==2', ""),
            ('? 1==1\nv="hey"\n? v=="hey"', ""),
            ('? 1==1\np="ok"\nf(x)=p\n? f(1)=="ok"', ""),
            ('? 1==1\np="ok"\nf(x)=p\n? f(1)=="no"', "E_SHORT_TEST"),
            ('? 1==1\nv=2\nf(x)=g(x)\ng(y)=v\n? f(1)==2', ""),
            ('? f(1)==2\nv=2\nf(x)=g(x)\ng(y)=v', "E_SHORT_LOWER"),
            ('f(x)=g(x)\n? f(1)=="2"\nv=2\ng(y)="{v}"', "E_SHORT_LOWER"),
            ('? f(1)=="2"\nv=2\nf(x)="{v}"', "E_SHORT_LOWER"),
            ('? 1==1\nv=2\nu=v\nf(x)=v\n? f(1)==2', "E_SHORT_LOWER"),
            ('? 1==1\nv=[2]\nf(x)=v\n? f(1)==[2]', "E_SHORT_LOWER"),
        ]:
            raw = (text + "\n").encode()
            src.write_bytes(raw)
            for args in [("check", src.name), ("compile", src.name, image.name)]:
                p = subprocess.run([command, *args, "--json"], cwd=d, stdin=subprocess.DEVNULL, capture_output=True,
                                   env={"PATH": "", "HOME": d, "LC_ALL": "C"}, timeout=40)
                r = json.loads(p.stdout)
                if (p.stderr or src.read_bytes() != raw or r["source_sha256"] != hashlib.sha256(raw).hexdigest()
                        or image.exists() != (not code and args[0] == "compile")
                        or p.returncode != int(bool(code)) or r["success"] != (not code)
                        or bool(r["artifact_sha256"]) == bool(code)
                        or (code and r["diagnostics"][0]["code"] != code)
                        or (not code and r["written"] != {"status": "passed", "assertions": 2})):
                    raise AssertionError((text, args, p))
            if image.exists():
                if hashlib.sha256(image.read_bytes()).hexdigest() != r["artifact_sha256"]:
                    raise AssertionError((text, args, "wrong artifact"))
                image.unlink()
