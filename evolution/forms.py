"""Choose, edit and learn compact source representations with BAIFAI guest checks."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

import tiktoken

ROOT = Path(__file__).resolve().parents[1]
CLI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
FULL = ["--full"] * (CLI.parent.name == "cli")  # the command written in BAIFAI only counts what is proven otherwise
GUEST = ROOT / "target/baifai/rebuilt.bf"
os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / "target/tokenizer-cache"))


def wire(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Rejected(ValueError):
    """Keep the full compiler response available to local repair tools."""

    def __init__(self, command, result):
        super().__init__(f"{command} failed: {(result.stdout or result.stderr)[:512]}")
        self.response = result.stdout


def invoke(work, *args):
    result = subprocess.run([CLI, *args, *FULL, "--json"], cwd=work, text=True,
                            capture_output=True, timeout=120)
    if result.returncode:
        raise Rejected(args[0], result)
    return json.loads(result.stdout)


def guest(work, source):
    """Use fresh output paths, never substitute a native build."""
    src = work / ("in.json" if source.lstrip().startswith("{") else "in.bfc")
    src.write_bytes(source.encode())
    binary = work / "out.bf"
    binary.unlink(missing_ok=True)
    build = invoke(work, "self-build", src, binary, "--compiler", GUEST, "--cross-check")
    data = binary.read_bytes()
    if not (build["success"] and build["cross_checked"] and not build["partial"]
            and build["compiler_sha256"] == sha256(GUEST.read_bytes()).hexdigest()
            and build["sha256"] == sha256(data).hexdigest()):
        raise ValueError("guest build did not match")
    return data, {k: build[k] for k in ("program_id", "compiler_sha256", "sha256")}


def prove_and_run(work, evidence):
    proof = invoke(work, "verify", "out.bf", "--require-proven", "--no-cache",
                   "--genes-dir", ROOT / "genes", "--gene", "tactic.tuple_scalarize")
    run = invoke(work, "run", "out.bf", "--no-cache", "--max-steps", "10000000")
    if not (proof["program_id"] == run["program_id"] == evidence["program_id"]
            and proof["success"] and proof["reports"] and run["success"] and run["tests"]
            and all(x["certificate"]["status"] == "proven" for x in proof["reports"])
            and all(x["status"] == "passed" for x in run["tests"])):
        raise ValueError("require proven functions and passing tests")
    evidence.update(proven=len(proof["reports"]), passed=len(run["tests"]))


def delete_closer(source, edit):
    """Offsets are bytes in the exact rejected input, including CRLF."""
    data = source.encode()
    at = edit.get("byte")
    if (edit.get("source_sha256") != sha256(data).hexdigest()
            or edit.get("delete") != ")" or type(at) is not int
            or not 0 < at < len(data) or data[at-1:at+1] != b"))"):
        raise ValueError("stale or invalid delimiter repair")
    return (data[:at] + data[at+1:]).decode()


def repair(work, source):
    """Try exactly one compiler-suggested edit. Never guess or loop."""
    try:
        guest(work, source)
    except Rejected as failure:
        errors = json.loads(failure.response).get("diagnostics", [])
        if len(errors) != 1 or errors[0].get("code") != "E_COMPACT_SYNTAX":
            raise
        diagnostic = errors[0]
        edit = diagnostic.get("details", {}).get("repair")
        if not edit:
            raise
    else:
        raise ValueError("source already compiles")
    fixed = delete_closer(source, edit)
    _, report = guest(work, fixed)
    alias = diagnostic["alias"]
    query = invoke(work, "query", "out.bf", alias, "--no-cache")
    if not query["affected_tests"]:
        raise ValueError("no tests depend on the repaired function")
    # The strict gate enables the full set of proof tactics for folds and
    # opaque comparisons. A bounded pass is insufficient.
    check = invoke(work, "check", "out.bf", "--strict-total", "--no-cache")
    run = invoke(work, "run", "out.bf", "--no-cache", "--max-steps", "10000000")
    if not (check["success"] and check["status"] == "complete" and run["success"]
            and check["program_id"] == run["program_id"] == report["program_id"]
            and run["tests"] and all(t["status"] == "passed" for t in run["tests"])):
        raise ValueError("repair requires strict totality and passing tests")
    return fixed, dict(report, alias=alias, edit=edit, corrected_sha256=sha256(fixed.encode()).hexdigest(),
                       strict_total=True, passed=len(run["tests"]))


def graph(work, source, alias, change=None):
    """Edit one function body instruction. Alias references re-link callers."""
    original, evidence = guest(work, source)
    query = invoke(work, "query", "out.bf", alias, "--no-cache")
    editable = invoke(work, "inspect", "out.bf", "--source", "--no-cache")
    node = next((n for n in editable["declarations"] if n.get("bind") == alias
                 and n["k"] == "fn"), None)
    if node is None:
        raise ValueError("target must be an editable function")
    ident = query["node"]["node_id"]
    blocks = node["body"]["b"]
    if change is None:
        return dict(evidence, alias=alias, node_id=ident, blocks=blocks,
                    dependencies=query["dependencies"], dependents=query["direct_dependents"],
                    affected_tests=query["affected_tests"])
    if not query["affected_tests"]:
        raise ValueError("edit requires an affected test")
    if not isinstance(change, list) or len(change) != 5 or change[0] != ident:
        raise ValueError("expected [current_node_id,block,instruction,column,replacement]")
    _, b, i, col, value = change
    if any(type(n) is not int or n < 0 for n in (b, i, col)) or col == 0:
        raise ValueError("bad coordinate or attempt to rewrite a destination")
    if guest(work, wire(editable))[0] != original:
        raise ValueError("editable source did not round-trip")
    try:
        inst = blocks[b]["i"][i]
        previous = inst[col]
    except IndexError as exc:
        raise ValueError("out of bounds") from exc
    if isinstance(previous, (list, dict)) or isinstance(value, (list, dict)):
        raise ValueError("expected a scalar edit")
    inst[col] = value
    output = wire(editable)
    data, updated = guest(work, output)
    if data == original:
        raise ValueError("no change")
    prove_and_run(work, updated)
    return output, dict(updated, previous=previous, node_id=invoke(
        work, "graph", "out.bf")["aliases"][alias])


# A narrow, non-recursive dictionary format. Only pure numeric/boolean trees
# with positional inputs can become operations. No calls, bindings or strings.
OPS = set("w+ w- w* + - * == != < <= > >= band bor bxor << >> & | sel clamp "
          "sadd ssub smul sdiv_or smod_or bits putbits".split())
TOKEN = re.compile(r';[^\n]*|b?"(?:[^"\\]|\\.)*"|[^\s()\[\]{}";:]+|[^\s]', re.S)
PARAM = re.compile(r"\$[0-7]")
ATOM = re.compile(r"\$[0-7]|-?[0-9]+|true|false")
SIG = re.compile(r"\bfn\s+([\w.]+)\s*\(\s*((?:[Ii]\s+){0,7}[Ii])?\s*\)\s*->\s*[Ii]\s*[:=]")


def shorten(source):
    def signature(match):
        return f"fn {match[1]} {len((match[2] or '').split())}:"
    # Exclude quoted literals from transformations.
    parts = []
    pos = 0
    for tok in TOKEN.finditer(source):
        if tok[0].startswith((";", '"', 'b"')):
            parts.append(SIG.sub(signature, source[pos:tok.start()]))
            parts.append(" " if tok[0].startswith(";") else tok[0])
            pos = tok.end()
    parts.append(SIG.sub(signature, source[pos:]))
    return "".join(parts).strip()


def patterns(source):
    """Find pure subtrees and canonicalize parameters by first use."""
    stack = []
    for tok in TOKEN.finditer(source):
        s = tok[0]
        if s.startswith(";"):
            continue
        if s == "(":
            stack.append((tok.start(), []))
            continue
        if s != ")":
            if stack:
                stack[-1][1].append(s)
            continue
        if not stack:
            raise ValueError("unbalanced compact source")
        start, items = stack.pop()
        valid = (len(items) > 1 and items[0] in OPS and tok.end() - start <= 512 and
                 all(x.startswith("(") or ATOM.fullmatch(x) for x in items[1:]))
        tree = "(" + " ".join(items) + ")" if valid else "!"
        if stack:
            stack[-1][1].append(tree)
        if valid and "$" in tree:
            args = list(dict.fromkeys(PARAM.findall(tree)))
            op = PARAM.sub(lambda m: "$" + str(args.index(m[0])), tree)
            yield start, tok.end(), op, args
    if stack:
        raise ValueError("unbalanced compact source")


def validate(ops):
    if not isinstance(ops, list) or len(ops) > 32:
        raise ValueError("expected at most 32 templates")
    for op in ops:
        if not isinstance(op, str) or not any(
                a == 0 and b == len(op) and tree == op for a, b, tree, _ in patterns(op)):
            raise ValueError("invalid or noncanonical template")


def library_id(ops):
    validate(ops)
    return sha256(wire(ops).encode()).hexdigest()


def encode(source, ops):
    """Choose outermost non-overlapping matches, with no implicit library."""
    pos, pieces = 0, []
    for a, b, op, args in sorted(patterns(source)):
        if a >= pos and op in ops:
            pieces.extend([source[pos:a], f"(~{ops.index(op)} {' '.join(args)})"])
            pos = b
    return "".join(pieces) + source[pos:]


def expand(source, ops):
    validate(ops)
    # A template argument is an atomic value. Nested templates cannot expand.
    pieces, pos = [], 0
    tokens = list(TOKEN.finditer(source))
    for i, tok in enumerate(tokens):
        if not re.match(r"~[0-9]", tok[0]):
            continue
        if not re.fullmatch(r"~[0-9]+", tok[0]) or not i or tokens[i-1][0] != "(":
            raise ValueError("malformed operation")
        index = int(tok[0][1:])
        if index >= len(ops):
            raise ValueError("unknown operation")
        op = ops[index]
        count = len(set(PARAM.findall(op)))
        args = [t[0] for t in tokens[i+1:i+1+count]]
        end = i + 1 + count
        if end >= len(tokens) or tokens[end][0] != ")" or not all(ATOM.fullmatch(x) for x in args):
            raise ValueError("wrong arity or non-atomic argument")
        pieces.extend([source[pos:tokens[i-1].start()], PARAM.sub(lambda m: args[int(m[0][1])], op)])
        pos = tokens[end].end()
    return "".join(pieces) + source[pos:]


def mine(work, sources, count, harness=lambda source: source):
    """Mine source only. A fixed external test harness may wrap benchmark answers."""
    programs, seen = {}, defaultdict(set)
    for src in sources:
        data, evidence = guest(work, harness(src))
        prove_and_run(work, evidence)
        pid = evidence["program_id"]
        if pid in programs:
            raise ValueError("duplicate program")
        programs[pid] = (src, data, evidence)
        for _, _, op, _ in patterns(src):
            seen[op].add(pid)
    if len(programs) < 2:
        raise ValueError("need two distinct successful programs")
    # Greedy dictionary search. Charge the exact serialized dictionary once.
    def cost(ops):
        return (count(wire(ops)) if ops else 0) + sum(
            count(encode(src, ops)) for src in sources)
    ops = []
    before = best = cost(ops)
    eligible = [op for op, ids in seen.items() if len(ids) > 1]
    for _ in range(32):
        choices = [(cost(ops + [op]), op) for op in eligible if op not in ops]
        if not choices or min(choices)[0] >= best:
            break
        best, winner = min(choices)
        ops.append(winner)
    for src, data, evidence in programs.values():
        compact = encode(src, ops)
        if guest(work, harness(expand(compact, ops)))[0] != data:
            raise ValueError("expansion changed guest output")
        evidence.update(original=count(src), encoded=count(compact))
    return ops, dict(programs=[x[2] for x in programs.values()], original=before,
                     encoded_with_library=best, library_tokens=count(wire(ops)) if ops else 0,
                     library_sha256=library_id(ops))


def select(work, source, count, ops=None, alternatives=(), shared=None):
    original, evidence = guest(work, source)
    editable = wire(invoke(work, "inspect", "out.bf", "--source", "--no-cache"))
    compact = invoke(work, "compact", "out.bf", "--no-cache")["compact_wire"]
    candidates = {"original": source, "wire": editable, "compact": compact,
                  "short": shorten(compact)}
    if not source.lstrip().startswith("{"):
        candidates["short_input"] = shorten(source)
    if shared is not None and (ops is None or library_id(ops) != shared):
        raise ValueError("shared library digest mismatch")
    if ops is not None:
        evidence.update(library_sha256=library_id(ops), library_tokens=count(wire(ops)),
                        previously_shared=shared is not None)
    prefix = ""
    if ops:
        if shared is None:
            prefix = wire(ops) + "\n"
        for label in ("short", "short_input"):
            if label in candidates:
                candidates["learned_" + label] = prefix + encode(candidates[label], ops)
    candidates.update({f"extra_{i}": alt for i, alt in enumerate(alternatives)})
    attempts = {}
    for label, text in candidates.items():
        record = attempts[label] = dict(tokens=count(text), equivalent=False)
        try:
            src = expand(text[len(prefix):], ops) if label.startswith("learned_") else text
            record["equivalent"] = label == "original" or guest(work, src)[0] == original
        except ValueError as exc:
            record["failure"] = str(exc)
    best = min((k for k in attempts if attempts[k]["equivalent"]),
               key=lambda k: attempts[k]["tokens"])
    text = candidates[best]
    fmt = "json" if text.lstrip().startswith("{") else "bfc"
    if best.startswith("learned_"):
        fmt = "bfx-body" if shared else "bfx"
    return text, dict(evidence, selected=best, format=fmt, attempts=attempts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokenizer", choices=("o200k_base", "cl100k_base"), default="o200k_base")
    actions = parser.add_subparsers(dest="command", required=True)
    for command, description in {
        "select": "Find the fewest source tokens among byte-identical alternatives",
        "graph": "Show one alias, its edges and editable instruction coordinates",
        "edit": "Change one instruction field and require proofs and passing tests",
        "repair": "Remove one extra closing parenthesis and require a proven, tested guest build",
        "mine": "Extract reusable templates from two or more tested compact modules",
        "expand": "Expand a dictionary-encoded module and require a guest build",
    }.items():
        sub = actions.add_parser(command, help=description)
        sub.add_argument("input", type=Path)
        if command == "select":
            sub.add_argument("--also", type=Path, action="append", default=[])
        if command == "repair":
            sub.add_argument("--brief", action="store_true", help="Omit audit hashes from the reply")
        if command in ("select", "expand"):
            sub.add_argument("--library", type=Path)
            sub.add_argument("--shared", help="Expected SHA-256 of a previously shared library")
        if command in ("graph", "edit"):
            sub.add_argument("alias")
        if command == "edit":
            sub.add_argument("change", type=json.loads,
                             help="JSON [node_id, block, instruction, column, replacement]")
        if command == "mine":
            sub.add_argument("others", nargs="+", type=Path)
        if command != "graph":
            sub.add_argument("-o", "--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.input.read_bytes().decode() if args.command == "repair" else args.input.read_text()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        if args.command == "graph":
            print(wire(graph(work, source, args.alias)))
            return
        if args.command == "repair":
            result, report = repair(work, source)
            if args.brief:
                report = dict(alias=report["alias"], deleted_byte=report["edit"]["byte"],
                              strict_total=report["strict_total"], passed=report["passed"])
        elif args.command == "edit":
            result, report = graph(work, source, args.alias, args.change)
        elif args.command == "expand":
            if args.library or args.shared:
                if not args.library or not args.shared:
                    raise ValueError("external library requires both --library and --shared")
                ops, body = json.loads(args.library.read_text()), source
                if library_id(ops) != args.shared:
                    raise ValueError("shared library digest mismatch")
            else:
                header, body = source.split("\n", 1)
                ops = json.loads(header)
            result = expand(body, ops)
            _, report = guest(work, result)
            report["library_sha256"] = library_id(ops)
        else:
            enc = tiktoken.get_encoding(args.tokenizer)
            def count(text):
                return len(enc.encode_ordinary(text))
            if args.command == "mine":
                ops, report = mine(work, [source] + [p.read_text() for p in args.others], count)
                result = wire(ops)
            else:
                ops = None
                if args.library:
                    ops = json.loads(args.library.read_text())
                    validate(ops)
                result, report = select(work, source, count, ops,
                                        [p.read_text() for p in args.also], args.shared)
            report["tokenizer"] = args.tokenizer
            report["tokenizer_version"] = tiktoken.__version__
        # Never overwrite the caller's source or prior output.
        with args.output.open("xb") as stream:
            stream.write(result.encode())
        print(wire(report))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit(str(error))
