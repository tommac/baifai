"""Keep docs/GUIDE.md true, complete and published.

    guide.py            compile and run every program in the guide, and look for operators it leaves out
    guide.py --live     compare the committed guide with what baifai.dev gives a reader on the web and over MCP

The first also checks the two ways to the guide: `baifai guide` (toolchain/guide.bfc) and the skill in plugins/baifai.

A block marked bfc or bfp has to pass the strict gate and its own tests. A block marked "refuse CODE" has to be
refused with that code. One marked "tested" has to pass its tests without a proof; when the gate learns to prove it,
this check asks for the mark to go. All use the guest compiler named by BAIFAI_COMPILER, or target/baifai/rebuilt.bf.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/GUIDE.md"
CLI = ROOT / "target/release/baifai"
GUEST = ROOT / "target/baifai/rebuilt.bf"
SITE = "https://baifai.dev"
COMMAND = ROOT / "toolchain/guide.bfc"
SKILL = ROOT / "plugins/baifai/skills/baifai/SKILL.md"
# Claude Code shows an agent 30,000 characters of what a command prints and puts the rest in a file.
SHOWN = 29_500
COMMANDS = ("assemble", "build-total", "run")
# Second names for an operator. The guide shows the first name in a program.
SAME = {
    "add": "+", "sub": "-", "mul": "*", "div": "/", "mod": "%", "wadd": "w+", "wsub": "w-", "wmul": "w*",
    "bit_and": "band", "bit_or": "bor", "bit_xor": "bxor", "shl": "<<", "shr": ">>", "ushr": ">>>",
    "eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">=", "and": "&", "or": "|", "not": "!",
    "try": "?", "pipe": "|>", "bi_from_i64": "bi", "bi_add": "bi+", "bi_sub": "bi-", "bi_mul": "bi*",
    "bi_eq": "bi==", "bi_lt": "bi<", "bi_le": "bi<=", "bi_gt": "bi>", "bi_ge": "bi>=",
    "bytes_from_u8_list": "u8_list_to_bytes", "match_adt": "match", "fold_adt": "cata", "list_of": "list",
    **{"list_" + name: name for name in ("range", "map", "filter", "fold", "scan", "tabulate")},
}
# Rare enough that a mention in the text will do. "unp" exists only with the gene wire.tuple_unpack.
MENTION = {"copy", "proj", "ctor", "call", "call_self", "call_scc", "call_inst", "hole", "untag"}
SKIP = {"unp", "call_inst", "call_self", "untag"}


def blocks(text):
    """Yield (line, kind, "tested" or a refusal code or None, source) for every program in the guide."""
    for found in re.finditer(r"^```(bf\w*)([^\n]*)\n(.*?)^```$", text, re.M | re.S):
        line = text[:found.start()].count("\n") + 2
        mark = re.fullmatch(r"(?: (tested)| refuse (E_[A-Z_]+))?", found[2])
        if found[1] not in ("bfc", "bfp") or not mark:
            raise SystemExit(f"docs/GUIDE.md:{line - 1}: unknown kind of block: {found[1]}{found[2]}")
        yield line, found[1], mark[1] or mark[2], found[3]


def operators():
    """Every operator that the compact frontend accepts, read from its source in BAIFAI."""
    source = (ROOT / "toolchain/compact.bfc").read_text()
    names = set()
    for function in ("bin_arith_op_name", "bin_cmp_op_name", "lower_compound"):
        body = re.search(rf"^fn {function}\(.*?(?=^fn )", source, re.M | re.S)
        if not body:
            raise SystemExit(f"toolchain/compact.bfc has no function {function}: update tests/guide.py")
        # Arms of the outer case: ("name" ...) or (("name" "same") ...) at the start of a line.
        depth = "    " if function != "lower_compound" else "        "
        for arm in re.finditer(rf'^{depth}\((\((?:"[^"]+"\s*)+\)|"[^"]+")', body[0], re.M):
            names.update(re.findall(r'"([^"]+)"', arm[1]))
    if len(names) < 100:
        raise SystemExit(f"found only {len(names)} operators in toolchain/compact.bfc: update tests/guide.py")
    return names


def words(source):
    source = re.sub(r";.*", "", re.sub(r'b?"(?:\\.|[^"\\])*"', '""', source))
    found = set(re.findall(r"[^\s()\[\]{}:]+", source))
    return found | ({"?"} if re.search(r"[)\]\w]\?", source) else set())


def baifai(*args):
    env = dict(os.environ, BAIFAI_COMPILER=os.environ.get("BAIFAI_COMPILER") or str(GUEST))
    done = subprocess.run([CLI, *map(str, args), "--json"], cwd=ROOT, env=env, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lines = [line for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        raise SystemExit(f"baifai {args[0]} gave no result: {done.stderr or done.stdout}")
    return json.loads(lines[-1])


def codes(result):
    """The codes in a failed result, also those of the failure behind a counterexample."""
    out = set()
    for item in result.get("diagnostics", []):
        out |= {item.get("code"), (item.get("details") or {}).get("underlying_code")}
    return out - {None}


def check():
    text = GUIDE.read_text()
    problems, shown, passed, unproven, refused, tests = [], set(), 0, 0, 0, 0
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        first = {}
        for line, kind, code, source in blocks(text):
            path = Path(folder) / f"block{line}.{kind}"
            path.write_text(source)
            first[line] = pool.submit(baifai, "build-total", path, path.with_suffix(".bf"), "--no-cache")
        for line, kind, code, source in blocks(text):
            here = f"docs/GUIDE.md:{line}"
            path = Path(folder) / f"block{line}.{kind}"
            built = first[line].result()
            if code == "tested":
                if built["success"] or codes(built) - {"E_TOTAL_UNPROVEN", "E_TOTAL_DIVERGE_FORBIDDEN"}:
                    problems.append(f"{here}: marked as tested, but the gate says "
                                    + (", ".join(sorted(codes(built))) or "that it is proven: remove the mark"))
                    continue
                built = baifai("assemble", path, path.with_suffix(".bf"), "--no-cache")
            elif code:
                refused += 1
                if built["success"] or code not in codes(built):
                    problems.append(f"{here}: expected a refusal with {code}, got "
                                    + (", ".join(sorted(codes(built))) or "a program that passes"))
                continue
            shown |= words(source)
            if not built["success"]:
                first = built["diagnostics"][0]
                problems.append(f"{here}: {first['code']} in {first.get('alias')}: {first['message']}")
                continue
            ran = baifai("run", path.with_suffix(".bf"), "--allow-io", "--no-cache")
            failed = [test["name"] for test in ran.get("tests", []) if test["status"] != "passed"]
            if not ran["success"] or failed:
                problems.append(f"{here}: test {', '.join(failed) or '?'} fails: "
                                + ", ".join(sorted({(t.get('diagnostic') or {}).get('code', '?') for t in ran["tests"]
                                                    if t["status"] != "passed"})))
                continue
            passed += code is None
            unproven += code is not None
            tests += len(ran["tests"])
    if passed < 10 or refused < 5:
        problems.append(f"only {passed} programs and {refused} refusals were found in the guide")

    prose = re.sub(r"^```.*?^```$", "", text, flags=re.M | re.S)
    mentioned = shown.union(*(words(code) for code in re.findall(r"`([^`\n]+)`", prose)))
    for name in sorted(operators() - SKIP):
        name = SAME.get(name, name)
        if name not in (mentioned if name in MENTION else shown):
            problems.append(f"the guide has no program that uses the operator {name}")
    schema = baifai("schema")
    for name in schema["effects"]:
        if name not in mentioned:
            problems.append(f"the guide does not mention the effect {name}")
    for name in schema["compact_wire_intrinsics"]:
        name = re.split(r"[\[\s]", name)[0]
        if SAME.get(name, name) not in mentioned:
            problems.append(f"the guide does not mention {name}, which `baifai schema` lists")
    if problems:
        raise SystemExit("The language guide is out of date. Correct docs/GUIDE.md in the same change:\n  "
                         + "\n  ".join(problems))
    print(f"docs/GUIDE.md: {passed} programs proven, {unproven} tested without a proof, {tests} tests passed, {refused} refusals as described, "
          f"all {len(operators() - SKIP)} operator names covered")


def command(questions):
    """What `baifai guide NAMES` prints for each question, computed by the module that the command links: (is it an answer?, text)."""
    source = COMMAND.read_text().replace("@GUIDE@", GUIDE.read_bytes().hex())
    for i, names in enumerate(questions):
        ask = "(list S " + " ".join(json.dumps(n) for n in names) + ")" if names else "(list_new S)"
        source += f'\ntest shown_{i} eff(io.out):(match (@guide_command {ask}) ((e) (emit (tup false e))) ((s) (emit (tup true s))))\n'
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "guide.bfc"
        path.write_text(source)
        built = baifai("build-total", path, path.with_suffix(".bf"), "--no-cache")
        if not built["success"]:
            raise SystemExit(f"toolchain/guide.bfc: {built['diagnostics'][0]['code']}: {built['diagnostics'][0]['message']}")
        ran = baifai("run", path.with_suffix(".bf"), "--allow-io", "--no-cache", "--max-steps", "100000000")
    if not ran["success"]:
        raise SystemExit(f"toolchain/guide.bfc: its tests fail: {json.dumps(ran)[:600]}")
    shown = {t["name"]: t.get("output") for t in ran["tests"]}
    return {tuple(names): json.loads(shown[f"shown_{i}"])["tuple"] for i, names in enumerate(questions)}


def check_ways():
    """`baifai guide` must give everything, in pieces an agent sees whole, and the skill must say only what is so."""
    text, skill, problems = GUIDE.read_text(), SKILL.read_text(), []
    titles = re.findall(r"^## (.*)$", text, re.M)
    section = {t: "## " + t + rest for t, rest in zip(titles, re.split(r"^## .*$", text, flags=re.M)[1:])}
    named = {tuple(m.split()) for m in re.findall(r"`baifai guide ([^`]+)`", skill)}
    # Every section by the first word of its title, whether or not the usual answer has it.
    answers = command([(), ("all",), *sorted(named | {(t.split()[0].strip(":,"),) for t in titles})])
    fine, usual = answers.pop(())
    left_out = [t for t in titles if section[t] not in usual]
    if not fine or len(usual) > SHOWN:
        problems.append(f"`baifai guide` prints {len(usual)} characters, and an agent sees at most {SHOWN} at once: "
                        "name another section in guide_rare")
    for title in left_out:
        if f"\n  {title}\n" not in usual:
            problems.append(f"`baifai guide` leaves out the section '{title}' without saying so")
    if answers.pop(("all",)) != [True, text]:
        problems.append("`baifai guide all` is not docs/GUIDE.md")
    for names, (fine, part) in answers.items():
        if not fine or not any(part.startswith(section[t]) for t in titles):
            problems.append(f"`baifai guide {' '.join(names)}` finds no section")
    head = re.match(r"---\nname: (.*)\ndescription: (.*)\n---\n", skill)
    if not head or head[1] != SKILL.parent.name or len(head[2]) > 1024:
        problems.append("the skill needs a name like its folder and a description of at most 1,024 characters")
    if missing := [c for c in re.findall(r"`baifai ([a-z-]+)", skill) if c != "guide" and c not in COMMANDS]:
        problems.append(f"the skill names commands that baifai doesn't have: {', '.join(missing)}")
    if problems:
        raise SystemExit("The ways to the guide are wrong:\n  " + "\n  ".join(problems))
    print(f"baifai guide: {len(usual)} characters at once, {len(left_out)} sections by name; the skill agrees")


def fetch(path, body=None):
    # curl, because the server speaks only TLS 1.3 and the Python that comes with macOS does not.
    command = ["curl", "-sS", "--fail", "--max-time", "60", "-A", "baifai-guide-check",
               "-H", "Accept: application/json, text/event-stream, text/plain", SITE + path]
    if body is not None:
        command += ["-H", "Content-Type: application/json", "-H", "MCP-Protocol-Version: 2025-06-18",
                    "--data-binary", json.dumps(body)]
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode:
        raise SystemExit(f"{SITE}{path}: {done.stderr.decode().strip()}")
    return done.stdout.decode()


def ask(tool, **arguments):
    reply = json.loads(fetch("/mcp", dict(jsonrpc="2.0", id=1, method="tools/call",
                                          params=dict(name=tool, arguments=arguments))))
    return (reply.get("result") or {}).get("structuredContent") or {}


def live():
    wanted = subprocess.check_output(["git", "show", "HEAD:docs/GUIDE.md"], cwd=ROOT).decode()
    problems = []
    if fetch("/docs/guide.txt") != wanted:
        problems.append("https://baifai.dev/docs/guide.txt differs from the committed docs/GUIDE.md")
    if "/docs/guide.txt" not in fetch("/llms.txt"):
        problems.append("https://baifai.dev/llms.txt does not link the guide")
    if problems:
        raise SystemExit("\n".join(problems) + "\nPublish it: website/README.md, \"The language guide\"")
    print("https://baifai.dev/docs/guide.txt is the committed guide, and llms.txt links it")
    # The machine compiles the MCP texts into its image, so they follow with the next image and not with an upload.
    found = [r["id"] for r in ask("search", query="how to write BAIFAI").get("results") or []]
    if any(name.startswith("/docs/guide/") for name in found):
        print("MCP search finds the guide")
    else:
        print("::warning::MCP search on baifai.dev does not find the guide yet: the running image is older than it")


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        live()
    else:
        with ThreadPoolExecutor(1) as beside:
            ways = beside.submit(check_ways)
            check()
            ways.result()
