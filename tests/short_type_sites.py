"""Trace first typed refusals on the 16 frozen modules and their 62 expanded calls.

Run python3 -B tests/short_type_sites.py PATH_TO_GUEST [--tokens] >report.json
Use the original multi-request part protocol to keep dependency order fixed.
Every result identifies its actual target and input. A site is where the first
message points. An isolated literal is a second observation, never a causal proof.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "bench/complex"
SHORT = BASE / "short"
PIN = "5c19dcf5ebc828c431080873a4fb4e05953fb4f3b966f708f7859026831e476c"
VIEWS = "a722820f71d1b6de1ecc3216e6c7bd07fe36db826f20a90312acac693a54e4bf"
MIX = re.compile(r"^line \d+: (?:text and int|int and text) differ\b")
CONTROLS = {
    "invalid_addition": ('bad(x) = x + 1\nshow bad("Ada")\n', 1),
    "separate_fields": ('pair() = {"name":"Ada", "score":1}\nshow pair()\n', 1),
    "repeated_key": ('bad() = {"price":1, "price":"Ada"}\nshow bad()\n', 1),
    "tagged_payload": ('items() = [{"kind":"text","payload":"Ada"},{"kind":"count","payload":1}]\nshow items()\n', 1),
    "different_branches": ('pick(x) = 1 if x else "Ada"\nshow pick(True)\n', 1),
    "explicit_product": ('rec Pair name score\npair() = Pair("Ada" 1)\n? pair().score == 1\n? pair().name == "Ada"\n', 0),
    "missing_field": ('entry() = {"price":1}\n? entry()["other"] == 1\n', 1),
}


def require(condition, context):
    if not condition:
        raise AssertionError(str(context)[:800])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fixtures():
    paths = sorted((BASE / "modules").glob("*.json")) + sorted((SHORT / "modules").glob("*.json"))
    h = hashlib.sha256()
    for path in paths + [SHORT / "respell.py"]:
        h.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    require(h.hexdigest() == PIN, ("changed fixture or respelling", h.hexdigest()))
    require(len(paths) == 16, paths)
    return paths


def locate(module, original, text, line, question):
    """Map a view diagnostic back only when the original declaration prefix is unique."""
    lines = text.splitlines()
    if line is None or not 1 <= line <= len(lines):
        return {"site": None, "declaration": None, "construct": "unlocated"}
    if question is not None and line == len(lines):
        return {"site": f"{module}/questions/{question['index']}/call",
                "declaration": question["fn"], "construct": "input_call"}
    start = line - 1
    while start and lines[start][:1].isspace():
        start -= 1
    prefix = lines[start:line]
    name = re.match(r"(?:class |def )?([A-Za-z_]\w*)", prefix[0])
    declaration = name[1] if name else None
    source = original.splitlines()
    matches = [i + len(prefix) for i in range(len(source)) if source[i:i + len(prefix)] == prefix]
    place = matches[0] if len(matches) == 1 else None
    expr = lines[line - 1].strip()
    if expr.startswith("{") and " for " in expr and ":" not in expr:
        construct = "set_comprehension"
    elif expr.startswith("{") and ":" in expr:
        construct = "map_expression"
    elif '"] - ' in expr:
        construct = "indexed_subtraction"
    elif " not in " in expr and '["' in expr:
        construct = "indexed_membership"
    elif expr.startswith("class "):
        construct = "class"
    else:
        construct = "source_line"
    return {"site": f"{module}/source/{place}" if place else None, "declaration": declaration,
            "construct": construct, "line_text": expr[:160]}


def mixed_fields(call):
    """Find distinct literal text keys with direct int and text values in one map."""
    candidates = []
    for node in ast.walk(ast.parse(call, mode="eval")):
        if not isinstance(node, ast.Dict):
            continue
        if not all(isinstance(k, ast.Constant) and type(k.value) is str for k in node.keys):
            continue
        if len(set(k.value for k in node.keys)) != len(node.keys):
            continue
        fields = [(k.value, type(v.value).__name__) for k, v in zip(node.keys, node.values)
                  if isinstance(v, ast.Constant) and type(v.value) in (str, int)]
        if {t for _, t in fields} == {"str", "int"}:
            candidates.append((node.col_offset, node.end_col_offset, fields, ast.get_source_segment(call, node)))
    return min(candidates, default=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", type=Path)
    parser.add_argument("--tokens", action="store_true", help="count visible command output using tiktoken")
    args = parser.parse_args()
    command = args.command.resolve()
    guest = digest(command.read_bytes())
    paths = fixtures()
    sys.path.insert(0, str(SHORT))
    from respell import respell
    if args.tokens:
        import tiktoken
        encoding = tiktoken.get_encoding("o200k_base")
    rows, controls = [], {}
    with tempfile.TemporaryDirectory(prefix="typed-sites-") as directory:
        work = Path(directory)
        src, selected = work / "module.b", work / "view.b"

        def invoke(*argv):
            result = subprocess.run([command, *argv], input=b"", capture_output=True, cwd=work, timeout=120,
                                    env={"HOME": directory, "LC_ALL": "C", "PATH": ""})
            require(not result.stderr, (argv, result.stderr))
            return result.returncode, result.stdout.decode()

        def cost(text):
            return len(encoding.encode_ordinary(text)) if args.tokens else None

        def check(text):
            selected.write_text(text)
            code, reply = invoke("check", selected, "--json")
            obj = json.loads(reply)
            require(code in (0, 1, 3) and obj["success"] is (code == 0), obj)
            require(obj["source_sha256"] == digest(text.encode()) and selected.read_text() == text, obj)
            require(bool(obj["diagnostics"]) == bool(code), obj)
            if code:
                require(not obj["artifact_sha256"] and not obj["generated"], obj)
            first = next(iter(obj["diagnostics"]), {})
            message = first.get("message", "")
            return dict(sha256=obj["source_sha256"], exit=code, diagnostic=first, tokens=cost(reply),
                        mixed=bool(MIX.match(message)), written=obj.get("written"),
                        exploration=obj.get("exploration"))

        for kind, (text, expected) in CONTROLS.items():
            c = check(text)
            require(c["exit"] == expected, (kind, c))
            if kind == "explicit_product":
                require(c["written"] == {"status": "passed", "assertions": 2}, c)
            elif kind == "missing_field":
                require(c["written"] == {"status": "failed", "assertions": 1}, c)
            else:
                require(c["mixed"], c)
            controls[kind] = c

        for path in paths:
            data = json.loads(path.read_text())
            original = respell(data["source"])
            src.write_text(original)
            pin = digest(original.encode())
            for index, question in enumerate([None] + data["questions"], start=-1):
                text, reads = original, []
                if question is not None:
                    question = dict(question, index=index)
                    names = [question["fn"]]
                    while True:
                        code, view = invoke("part", src, *names)
                        require(not code and view.startswith("# baifai " + pin + "\n"), (path, names, view[:120]))
                        reads.append(cost(view))
                        more = [name for line in view.splitlines() if line.startswith("# and those ")
                                for name in line.split()[3:]]
                        if not more:
                            break
                        new = list(dict.fromkeys(names + more))
                        require(len(new) > len(names) and len(reads) < 12, (path, names, more))
                        names = new
                    text = view + "\nshow " + question["call"] + "\n"
                result = check(text)
                result.update(module=path.stem, source_sha256=pin, question=index,
                              entry=question["fn"] if question else None, part_tokens=reads)
                result.update(locate(path.stem, original, text, result["diagnostic"].get("line"), question))
                if result["mixed"] and result["construct"] == "input_call":
                    found = mixed_fields(question["call"])
                    if found:
                        start, end, fields, literal = found
                        probe = check("sample() = " + literal + "\nshow sample()\n")
                        result.update(construct="heterogeneous_literal_fields", call_bytes=[start, end],
                                      literal_fields=fields, isolated_literal=probe)
                rows.append(result)
            require(src.read_text() == original, path)
    require(guest == digest(command.read_bytes()) and len(rows) == 78 and fixtures() == paths, "input changed")
    views = digest(b"".join(bytes.fromhex(r["sha256"]) for r in rows if r["entry"]))
    require(views == VIEWS, ("changed selected sources", views))
    counts = {}
    for label, subset in (("module", [r for r in rows if not r["entry"]]),
                          ("entry", [r for r in rows if r["entry"]])):
        mixed = [r for r in subset if r["mixed"]]
        counts[label] = dict(total=len(subset), codes=Counter(r["exit"] for r in subset),
                             mixed=len(mixed), by_construct=Counter(r["construct"] for r in mixed),
                             by_module=Counter(r["module"] for r in mixed),
                             by_site=Counter(r["site"] or "unknown" for r in mixed),
                             by_declaration=Counter(r["module"] + "/" + (r["declaration"] or "?") for r in mixed),
                             isolated_mixed=sum(r.get("isolated_literal", {}).get("mixed", False) for r in mixed))
    measured = ([c["tokens"] for c in controls.values()] + [r["tokens"] for r in rows] +
                [n for r in rows for n in r["part_tokens"]] +
                [r["isolated_literal"]["tokens"] for r in rows if "isolated_literal" in r])
    print(json.dumps(dict(guest=guest, pin=PIN, selected=views, tokenizer="o200k_base" if args.tokens else None,
                          visible_tokens=sum(measured) if args.tokens else None, counts=counts,
                          controls=controls, rows=rows), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
