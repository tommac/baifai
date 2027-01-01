"""Require the original truth value, failure and argument order from each short entry point."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile


def check(command):
    command = Path(command).resolve()
    # Label, function body, right assertion, wrong assertion, reason types may decline.
    cases = [
        ("boolean", "return True", "== True", "== False", ""),
        ("numeric", "return True", "== 1", "== 2", ""),
        ("reverse", "return False", "== False", "== True", ""),
        ("nested lookup", "return {1:2}.get(1, {1:3}.get(1, 1//0))", 'fails "division by zero"', "== 2", ""),
        ("found", "return {1:2}.get(1, 6)", "== 2", "== 6", ""),
        ("missing", "return {1:2}.get(5, 6)", "== 6", "== 2", ""),
        ("next default", "return next((x for x in [2,3]), 1//0)", 'fails "division by zero"', "== 2", ""),
        ("next empty", "return next((x for x in [2] if x > 2), 9)", "== 9", "== 2", ""),
        ("next filtered", "return next((w for w in ['a','cd'] if len(w) == 2), 'none')", "== 'cd'", "== 'a'", ""),
    ]
    for method in ("get", "pop", "setdefault"):
        body = "m = {}\n    m[1] = (2,3)\n    return m." + method + "(1,(1//0,2))"
        cases.append((method, body, 'fails "division by zero"', "== (2,3)", ""))
    for label, expr, right in [
        ("first only", "next(10 // x for x in [2,0])", "== 5"),
        ("with default", "next((10 // x for x in [2,0]), 9)", "== 5"),
        ("filter", "next((x for x in [2,0] if 10 // x), 9)", "== 2"),
        ("any", "any(10 // x for x in [2,0])", "== True"),
        ("all", "all(1 // x for x in [2,0])", "== False"),
        ("default first", "next((1 // 0 for x in [2]), [1][2])", 'fails "index"'),
    ]:
        cases.append((label, "return " + expr, right, 'fails "division by zero"', "generator"))
    cases.append(("reuse", "", "== [2,3]", "== [2,2]", "generator"))
    with tempfile.TemporaryDirectory() as directory:
        def run(*args):
            return subprocess.run([command, *args], input=b"", cwd=directory, capture_output=True,
                                  env={"HOME": directory, "PATH": "", "LC_ALL": "C"}, timeout=40)

        f = Path(directory, "entry.b")
        image = Path(directory, "image.bf")
        for label, body, right, wrong, reason in cases:
            for good, assertion in ((True, right), (False, wrong)):
                src = f"def f():\n    {body}\n? f() {assertion}\n"
                if label == "reuse":
                    src = f"f()\n  g = (x for x in [2,3])\n  [next(g,9),next(g,9)]\n? f() {assertion}\n"
                data = src.encode()
                f.write_bytes(data)
                plain = run(f.name)
                if plain.returncode != int(not good) or f.read_bytes() != data:
                    raise AssertionError((label, src, plain))
                for args in [("check", f.name)] + ([] if good else [("compile", f.name, image.name)]):
                    p = run(*args, "--json")
                    r = json.loads(p.stdout)
                    if (p.stderr or r["source_sha256"] != hashlib.sha256(data).hexdigest() or
                            image.exists() or f.read_bytes() != data):
                        raise AssertionError((label, src, p))
                    # A wrong assertion always fails. A correct one can be refused only
                    # for the identified generator boundary, and never credited then.
                    if good and p.returncode == 0:
                        if (not r["success"] or not r["artifact_sha256"] or
                                r["written"] != {"status": "passed", "assertions": 1} or
                                r["exploration"]["status"] != "complete"):
                            raise AssertionError((label, assertion, r))
                        continue
                    if (p.returncode != 1 or r["success"] or r["status"] != "failed" or
                            r["artifact_sha256"] or r["exploration"]["status"] != "not_run"):
                        raise AssertionError((label, assertion, r))
                    fault = r["diagnostics"][0]
                    if fault["code"] == "E_SHORT_LOWER":
                        if not reason or reason not in fault["message"] or r["written"]["status"] != "not_run":
                            raise AssertionError((label, assertion, r))
                    elif good or fault["code"] != "E_SHORT_TEST" or r["written"] != {"status": "failed", "assertions": 1}:
                        raise AssertionError((label, assertion, r))
    print(f"{len(cases)} paired verdicts, argument and generator checks")


def check_consumers(command):
    """Every skipped assertion and emitted artifact has to agree with the verdict."""
    cases = []

    def pair(label, lines, right, wrong, blocked="", header=""):
        body = "def f():\n" + "".join("    " + line + "\n" for line in lines.splitlines())
        cases.append((label, header + body, right, wrong, blocked))

    division = 'fails "division by zero"'
    for label, expr, right in [
        ("nested next", "next((y for x in [2,0] for y in [8//x]), 0)", "== 4"),
        ("nested any", "any(y for x in [2,0] for y in [8//x])", "== True"),
        ("nested all", "all(1//y for x in [2,0] for y in [x])", "== False"),
        ("skip", "next((1//x for x in [0,1,0] if x if 1//x), 9)", "== 1"),
        ("unpack", "next((x for x,y in [[1,2],[3]]), 9)", "== 1"),
        ("yield first", "next(([1][x] for x in [1,0] if 10//x), 9)", 'fails "no place 1"'),
        ("default first", "next((1//0 for x in [1]), [1][2])", 'fails "no place 2 (list index)"'),
    ]:
        pair(label, "return " + expr, right, division)
    for op in ("min", "max"):
        pair(op + " default", f"return {op}((1//x for x in [0]), default=[1][2])",
             'fails "no place 2"', division)
        pair(op + " key", f"return {op}((1//x for x in [1,0]), key=lambda y:[4][y])",
             'fails "no place 1"', division)
        pair(op + " tie", f"return {op}((x for x in [3,1]), key=lambda y:1)", "== 3", "== 1")
        pair(op + " eager", f"return {op}([1//x for x in [1,0]], key=lambda y:[4][y])",
             division, 'fails "no place 1"')
        pair(op + " key binding", f"return {op}((a for a,c in [[2,5],[1,4]] if a),key=lambda c:-c)",
             "== 2" if op == "min" else "== 1", "== 1" if op == "min" else "== 2")
        pair(op + " key capture", f"c=2\nreturn {op}((a for a,c in [[2,5],[1,9]] if a),key=lambda x:x+c)",
             "== 1" if op == "min" else "== 2", "== 2" if op == "min" else "== 1", "could capture")
    pair("nested minimum", "return min((x+y for x in [3,1] for y in [2,5]), default=None)",
         "== 3", "== 6")
    pair("typed index", 'return "a"[3]', 'fails "no place 3 (text index)"', 'fails "list index"')
    for expr in ("[1//i for i in [0,1] if [1][i]]", "sum(1//i for i in [0,1] if [1][i])"):
        pair("projection before next filter", "return " + expr, division, 'fails "no place 1"')
    pair("source first", "return next((x for x in [1//0]), [8][7])", division, 'fails "no place 7"')
    pair("eager list", "return any([10//x for x in [2,0]])", division, "== True")
    pair("text default", 'return next(("a" for x in [1] if False), "none")', '== "none"', "== None")
    pair("text lookup", 'return {1:"a"}.get(2,"none")', '== "none"', "== None")
    for method in ("pop", "setdefault"):
        pair(method, 'm={1:"a"}\nreturn m.' + method + '(2,"none")', '== "none"', "== None")
    pair("zero", "return next((x for x in [0,1]),9)", "== 0", "== 9")
    pair("false", "return next((x for x in [False,True]),True)", "== False", "== True")
    pair("none", "return next((x for x in [1] if False),None)", "== None", "== 1")
    pair("nested source", "return next((x for x in (1//y for y in [1,0])),5)", "== 1", division)
    pair("yielded cursor", "return any((y for y in []) for x in [1])", "== True", "== False", "generator")
    pair("pass to helper", "return head(7,(1//x for x in [1,0]))", "== 1", division,
         "generator", "def head(d, xs):\n    return next(xs,d)\n")
    pair("return a cursor", "return next(numbers(),7)", "== 1", division,
         "generator", "def numbers():\n    return (1//x for x in [1,0])\n")
    pair("reuse a cursor", "a=[(x for x in [2,3])]\nreturn [next(a[0],7),next(a[0],7)]",
         "== [2,3]", "== [2,2]", "generator")

    for label, container, store, value, reverse in [
        ("index", "{0:[1]}", "m[3]=a", "m[3]", False),
        ("default", "{0:[1]}", "", "m.setdefault(3,a)", False),
        ("reverse", "{0:[1]}", "", "m.setdefault(3,a)", True),
        ("get", "{0:[1]}", "m[3]=m.get(3,a)", "m[3]", False),
        ("nested", "{0:[[1]]}", "m[3]=[a]", "m[3][0]", False),
        ("update", "{0:[1]}", "m.update({3:a})", "m[3]", False),
        ("union", "{0:[1]}", "m|={3:a}", "m[3]", False),
        ("append", "[[1]]", "m.append(a)", "m[1]", False),
        ("append reverse", "[[1]]", "m.append(a)", "m[1]", True),
        ("insert", "[[1]]", "m.insert(0,a)", "m[0]", False),
        ("extend", "[[1]]", "m.extend([a])", "m[1]", False),
    ]:
        lines = ["m=" + container, "a=[]", store, "v=" + value,
                 "a.append(2)" if reverse else "v.append(2)", "return v" if reverse else "return a"]
        pair(label, "\n".join(filter(None, lines)), "== [2]", "== []", "second name")
    for op, read in [("m.insert(0,[5])",2), ("m.pop(0)",0), ("m.reverse()",0)]:
        lines = f"m=[[1],[3]]\na=[]\nm[1]=a\n{op}\nv=m[{read}]\nv.append(2)\nreturn a"
        pair("shifted " + op, lines, "== [2]", "== []", "second name")
    for last in ["v.append(2)\nreturn a", "a.append(2)\nreturn v"]:
        lines = "m={0:[1]}\na=[]\nm[3]=a\nm[4]=m[3]\nv=m[4]\n" + last
        pair("same map " + last[0], lines, "== [2]", "== []", "second name")
    # Only the last write reaches the read. A truncated set of sources can omit it.
    many = ["m={0:[1]}", "a=[]"]
    for i in range(1, 42):
        many.extend([f"b{i}=[{i}]", f"m[1]=b{i}"])
    many.extend(["m[1]=a", "v=m[1]", "v.append(2)", "return a"])
    pair("source limit", "\n".join(many), "== [2]", "== []", "too many possible sources")
    for label, init, store, take in [
        ("list", "[[1]]", "m.append", "m.pop()"),
        ("map", "{0:[1]}", "m[1]=", "m.pop(1)"),
    ]:
        lines = ["m=" + init, "a=[]"]
        for i in range(32):
            lines.extend([f"b{i}=[{i}]", f"{store}(b{i})"])
        lines.extend([store + "(a)", "v=" + take, "v.append(2)", "return a"])
        pair("remove from " + label, "\n".join(lines), "== [2]", "== []", "too many possible sources")
    for depth in (8, 9, 10, 13):
        wrap = "[" * depth + "a" + "]" * depth
        read = "m" + "[0]" * depth
        pair(f"depth {depth}", f"a=[]\nm={wrap}\nv={read}\nv.append(2)\nreturn a",
             "== [2]", "== []", "second name" if depth == 8 else "too many possible sources")
    pair("slice after replacement", "xs=[[1]]\nx=xs[0]\nv=xs[:]\nxs[0]=[]\nv[0].append(2)\nreturn x",
         "== [1,2]", "== [1]", "second name")
    pair("last tuple field", "a=[]\nm=(" + "1," * 100 + "a)\nv=m[100]\nv.append(2)\nreturn a",
         "== [2]", "== []", "second name")
    slices = ["v0=[[1]]*2"] + [f"v{i+1}=v{i}[:]" for i in range(10)]
    pair("shared slice chain", "\n".join(slices + ["v10[0].append(2)", "return v10[1]"]),
         "== [1,2]", "== [1]", "search for related places did not finish")
    pair("disjoint", "m={0:[1]}\na=[]\nm[3]=a\nv=m[0]\nv.append(2)\nreturn a", "== []", "== [2]")

    command = Path(command).resolve()
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder, "sample.b")
        image = Path(folder, "sample.bf")

        def run(*args):
            return subprocess.run([command, *args], cwd=folder, capture_output=True, input=b"",
                                  env={"HOME": folder, "PATH": "", "LC_ALL": "C"}, timeout=40)

        for label, body, right, wrong, blocked in cases:
            for good, assertion in ((True, right), (False, wrong)):
                data = (body + "? f() " + assertion + "\n").encode()
                src.write_bytes(data)
                plain = run(src.name)
                if plain.returncode != int(not good) or src.read_bytes() != data or image.exists():
                    raise AssertionError((label, data, plain))
                for op in ("check", "compile"):
                    emit = op == "compile"
                    p = run(op, src.name, *([image.name] if emit else []), "--json")
                    r = json.loads(p.stdout)
                    success = good and not blocked
                    if (src.read_bytes() != data or r["source_sha256"] != hashlib.sha256(data).hexdigest()
                            or p.returncode != int(not success) or p.stderr or r["success"] != success
                            or image.exists() != (success and emit) or bool(r["artifact_sha256"]) != success):
                        raise AssertionError((label, data, p))
                    if success:
                        if (r["written"] != {"status": "passed", "assertions": 1}
                                or r["exploration"]["status"] != ("skipped" if emit else "complete")):
                            raise AssertionError((label, data, r))
                        if emit:
                            if hashlib.sha256(image.read_bytes()).hexdigest() != r["artifact_sha256"]:
                                raise AssertionError((label, data, r))
                            image.unlink()
                    else:
                        fault = r["diagnostics"][0]
                        if (r["status"] != "failed" or r["exploration"]["status"] != "not_run"
                                or fault["code"] != ("E_SHORT_LOWER" if blocked else "E_SHORT_TEST")
                                or blocked not in fault["message"]
                                or r["written"] != ({"status": "not_run", "assertions": None} if blocked
                                                    else {"status": "failed", "assertions": 1})):
                            raise AssertionError((label, data, r))
    print(f"{len(cases)} consumer and alias pairs checked in three modes")
