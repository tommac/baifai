"""Keep docs/GUIDE.md true, complete and published.

    guide.py            compile and run every program in the guide, and look for operators it leaves out
    guide.py --live     compare the newest release's guide with what baifai.dev gives a reader on the web and over MCP

The first also checks `baifai guide` (toolchain/guide.bfc), which gives an agent the same text in pieces that it sees whole.

A block marked bfc or bfp has to pass the strict gate and its own tests. A block marked "refuse CODE" has to be
refused with that code. One marked "tested" has to pass its tests without a proof; when the gate learns to prove it,
this check asks for the mark to go. All use the guest compiler named by BAIFAI_COMPILER, or target/baifai/rebuilt.bf.
The short example from `baifai guide short` runs in the standalone interpreter and typed checker without a proof.
"""
import hashlib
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
# The command that the guide names.
CLI = ROOT / "target/cli/baifai"
GUEST = ROOT / "target/baifai/rebuilt.bf"
SITE = "https://baifai.dev"
REPO = "https://github.com/tommac/baifai"
COMMAND = ROOT / "toolchain/guide.bfc"
# Claude Code shows an agent 30,000 characters of what a command prints and puts the rest in a file.
SHOWN = 29_500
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
# Rare enough that a mention in the text will do. "unp" exists only with the gene wire.tuple_unpack, and no source can write "call_scc".
MENTION = {"copy", "proj", "ctor", "call", "call_self", "call_inst", "hole", "untag"}
SKIP = {"unp", "call_inst", "call_self", "call_scc", "untag"}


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
    names = {"cfg"}  # only as a whole body: `lower_fn_template` takes it
    for function in ("bin_arith_op_name", "bin_cmp_op_name", "lower_compound"):
        body = re.search(rf"^fn {function}\(.*?(?=^fn )", source, re.M | re.S)
        if not body:
            raise SystemExit(f"toolchain/compact.bfc has no function {function}: update tests/guide.py")
        # Arms of the outer case: ("name" ...) or (("name" "same") ...), in `lower_compound` at the start of a line.
        start = r"^        \(" if function == "lower_compound" else r"(?<=[ (])\("
        for arm in re.finditer(start + r'(\((?:"[^"]+"\s*)+\)|"[^"]+"(?=\s))', body[0], re.M):
            names.update(re.findall(r'"([^"]+)"', arm[1]))
    if len(names) < 100:
        raise SystemExit(f"found only {len(names)} operators in toolchain/compact.bfc: update tests/guide.py")
    # The frontend keeps a list of these words, because none of them can name a variant.
    kept = {
        "is_operator in toolchain/compact.bfc":
            re.findall(r'"([^"]+)"', re.search(r"^fn is_operator\(.*?\) true\)", source, re.M | re.S)[0]),
    }
    for place, words_there in kept.items():
        missing, extra = names - set(words_there), set(words_there) - names
        if missing or extra or len(words_there) != len(set(words_there)):
            raise SystemExit(f"{place} is not the list of operators: missing {sorted(missing)}, too many {sorted(extra)}, "
                             f"twice {sorted({w for w in words_there if words_there.count(w) > 1})}")
    return names


def words(source):
    source = re.sub(r";.*", "", re.sub(r'b?"(?:\\.|[^"\\])*"', '""', source))
    found = set(re.findall(r"[^\s()\[\]{}:]+", source))
    return found | ({"?"} if re.search(r"[)\]\w]\?", source) else set())


def baifai(*args):
    env = dict(os.environ, BAIFAI_COMPILER=os.environ.get("BAIFAI_COMPILER") or str(GUEST))
    whole = ["--full"]
    done = subprocess.run([CLI, *map(str, args), "--json", *whole], cwd=ROOT, env=env, text=True,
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


def check_profiles():
    """Build exactly what agents receive. The historical prompt must still fail as source."""
    profiles = ("first", "int", "adt", "total", "core", "game", "bitstruct", "verify", "meta")
    compiler = Path(os.environ.get("BAIFAI_COMPILER") or GUEST)
    digest = hashlib.sha256(compiler.read_bytes()).hexdigest()
    trial = json.loads((ROOT / "bench/first.json").read_text())["guide"] + "\n"
    with tempfile.TemporaryDirectory() as folder:
        for name in profiles:
            args = ("schema", "--guide", name)
            raw = subprocess.check_output([CLI, *args], cwd=ROOT)
            source = subprocess.check_output([CLI, *args, "--source"], cwd=ROOT)
            reply = baifai(*args, "--source")
            ext = {"core": "bf2.json", "game": "bfp"}.get(name, "bfc")
            if (not reply.get("success") or reply.get("profile") != name or reply.get("format") != ext
                    or reply.get("source", "").encode() != source):
                raise SystemExit(f"schema --guide {name} --source: inconsistent JSON or format")
            if name == "first":
                if raw != trial.encode() or source != b"fn f 2:(sadd $0 $1)\n; clamp\n":
                    raise SystemExit("first: keep the frozen prompt and separate its hint only in source mode")
                bad, out = Path(folder, "prompt.bfc"), Path(folder, "prompt.bf")
                bad.write_bytes(raw)
                refused = baifai("build-total", bad, out, "--no-cache")
                if refused.get("success") or "E_COMPACT_SYNTAX" not in codes(refused) or out.exists():
                    raise SystemExit("first: the trailing operator must still be refused as code")
            elif source != raw:
                raise SystemExit(f"schema --guide {name}: source differs from the complete program")
            path, out = Path(folder, f"{name}.{ext}"), Path(folder, f"{name}.bf")
            path.write_bytes(source)
            built = baifai("build-total", path, out, "--no-cache")
            scope = built.get("proof_scope", {})
            if (not built.get("success") or not built.get("total_proven") or not built.get("nodes")
                    or not built["guest"]["cross_checked"] or scope.get("compiler_sha256") != digest
                    or scope.get("artifact_sha256") != hashlib.sha256(out.read_bytes()).hexdigest()):
                raise SystemExit(f"schema --guide {name}: missing strict build evidence {built.get('diagnostics')}")
    unknown = baifai("schema", "--guide", "none", "--source")
    if "E_PROFILE" not in codes(unknown) or "source" in unknown:
        raise SystemExit("schema --guide none --source must refuse an unknown profile")
    for options in ([], ["--guide", "first", "--compact"]):
        bad = subprocess.run([CLI, "schema", "--source", *options], cwd=ROOT, capture_output=True)
        if bad.returncode != 2 or bad.stdout:
            raise SystemExit(f"schema --source {options}: expected a usage error and no program")
    print(f"schema --guide NAME --source: {len(profiles)} strict builds, 4 negative controls")


def check():
    text = GUIDE.read_text()
    problems, shown, passed, unproven, refused, tests = [], set(), 0, 0, 0, 0
    # The download contains GUIDE.md alone. The site also serves it outside the source tree.
    prose = re.sub(r"^```[^\n]*\n.*?^```$", "", text, flags=re.M | re.S)
    for target in re.findall(r"\]\(([^)\s]+\.md(?:#[^\s)]*)?)\)", prose):
        if not target.startswith("https://"):
            problems.append(f"the standalone guide needs an absolute link for {target}")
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
                found = built["diagnostics"][0]
                problems.append(f"{here}: {found['code']} in {found.get('alias')}: {found['message']}")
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


def check_command():
    """`baifai guide` must give everything, in pieces that an agent sees whole."""
    text, problems = GUIDE.read_text(), []
    titles = re.findall(r"^## (.*)$", text, re.M)
    section = {t: "## " + t + rest for t, rest in zip(titles, re.split(r"^## .*$", text, flags=re.M)[1:])}
    # Every section by the first word of its title, whether or not the usual answer has it.
    answers = command([(), ("all",), *sorted({(t.split()[0].strip(":,"),) for t in titles})])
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
    if problems:
        raise SystemExit("`baifai guide` is wrong:\n  " + "\n  ".join(problems))
    print(f"baifai guide: {len(usual)} characters at once, {len(left_out)} sections by name")


def check_short_guide():
    """Follow the standalone command's short-form instructions with no helpers on PATH."""
    with tempfile.TemporaryDirectory() as folder:
        env = {"HOME": folder, "PATH": "", "LC_ALL": "C"}

        def run(*args, code=0):
            result = subprocess.run([CLI, *args], cwd=folder, env=env, capture_output=True, text=True, timeout=20)
            if result.returncode != code or result.stderr:
                raise SystemExit(f"baifai {' '.join(args)} exited {result.returncode}: {result.stderr or result.stdout}")
            return result.stdout

        shown = run("guide", "short")
        sections = re.findall(r"^## [^\n]*short form[^\n]*\n.*?(?=^## |\Z)", GUIDE.read_text(), re.I | re.M | re.S)
        examples = re.findall(r"^```b\n(.*?)^```$", shown, re.M | re.S)
        if sections != [shown] or len(examples) != 1:
            raise SystemExit("baifai guide short must return the short section with its runnable example")
        source = Path(folder, "square.b")
        source.write_text(examples[0])
        expected = "49\n1 of 1 tests pass\n"
        if run(source.name) != expected:
            raise SystemExit("the interpreter did not display 49 and pass the check from guide short")
        checked = json.loads(run("check", source.name, "--json"))
        if (checked.get("success") is not True or checked.get("mode") != "typed" or checked.get("output") != expected
                or checked.get("written") != {"status": "passed", "assertions": 1}
                or checked.get("exploration", {}).get("status") != "complete"):
            raise SystemExit(f"typed check of guide short: {checked}")
        source.write_text(examples[0].replace("== 49", "== 48"))
        failed = json.loads(run("check", source.name, "--json", code=1))
        if (failed.get("success") is not False or "E_SHORT_TEST" not in codes(failed)
                or failed.get("written") != {"status": "failed", "assertions": 1} or failed.get("artifact_sha256")):
            raise SystemExit(f"wrong answer in guide short: {failed}")
    print("baifai guide short: exact section, interpreter and typed example, wrong answer refused")


def curl(url, *options):
    # curl, because the server speaks only TLS 1.3 and the Python that comes with macOS does not.
    done = subprocess.run(["curl", "-sS", "--fail", "--max-time", "60", *options, url], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode:
        raise SystemExit(f"{url}: {done.stderr.decode().strip()}")
    return done.stdout.decode()


def fetch(path, body=None):
    options = ["-A", "baifai-guide-check", "-H", "Accept: application/json, text/event-stream, text/plain"]
    if body is not None:
        options += ["-H", "Content-Type: application/json", "-H", "MCP-Protocol-Version: 2025-06-18",
                    "--data-binary", json.dumps(body)]
    return curl(SITE + path, *options)


def released():
    """The newest release and its guide. The site sends readers to that download, so it must not teach what the download refuses."""
    to = curl(REPO + "/releases/latest", "-o", os.devnull, "-w", "%{redirect_url}")
    tag = to.rsplit("/", 1)[-1]
    if not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise SystemExit(f"{REPO}/releases/latest leads to no release of BAIFAI: {to or 'no redirect'}")
    return tag, curl(f"{REPO.replace('github.com', 'raw.githubusercontent.com')}/{tag}/docs/GUIDE.md")


def ask(tool, **arguments):
    reply = json.loads(fetch("/mcp", dict(jsonrpc="2.0", id=1, method="tools/call",
                                          params=dict(name=tool, arguments=arguments))))
    return (reply.get("result") or {}).get("structuredContent") or {}


def live():
    tag, wanted = released()
    problems = []
    if fetch("/docs/guide.txt") != wanted:
        problems.append(f"https://baifai.dev/docs/guide.txt differs from docs/GUIDE.md of the newest release, {tag}")
    if "/docs/guide.txt" not in fetch("/llms.txt"):
        problems.append("https://baifai.dev/llms.txt does not link the guide")
    titles = {row[0] for row in json.loads(fetch("/search-guide.json"))}
    if missing := [t for t in re.findall(r"^## (.*)$", wanted, re.M) if t not in titles]:
        problems.append(f"the search on baifai.dev does not know these sections of the guide: {missing}")
    if problems:
        raise SystemExit("\n".join(problems) + "\nPublish it: website/README.md, \"The language guide\"")
    print(f"https://baifai.dev/docs/guide.txt is the guide of the newest release, {tag}, and llms.txt links it")
    if GUIDE.read_text() != wanted:
        print("docs/GUIDE.md in this checkout is another one. It goes live with the next release.")
    # The machine compiles the MCP texts into its image, so they follow with the next image and not with an upload.
    found = [r["id"] for r in ask("search", query="how to write BAIFAI").get("results") or []]
    if any(name.startswith("/docs/guide/") for name in found):
        print("MCP search finds the guide")
    else:
        print("::warning::MCP search on baifai.dev does not find the guide yet: the running image is older than it")


def check_shorter():
    """`baifai guide FILE.bfc` gives at most half of the guide for each program of the toolchain (the twelve of the trial 8b got at most a
    third, the largest modules here use nearly every operator), one function of it at most a third; the reply is cut only between the
    guide's paragraphs, and `baifai guide OP` finds an operator that the file doesn't use."""
    text, problems, sizes = GUIDE.read_text(), [], []
    named = sorted(set(re.findall(r"`\(?([a-z_][a-z_0-9]*)", text)))
    for path in sorted((ROOT / "toolchain").glob("*.bfc")):
        reply = baifai("guide", path)
        shown = reply.get("text", "")
        if not reply.get("success") or "\n## Not shown\n" not in shown:
            problems.append(f"baifai guide {path.name}: {json.dumps(reply)[:300]}")
            continue
        sizes.append(len(shown))
        if len(shown) * 2 > len(text):
            problems.append(f"baifai guide {path.name} prints {len(shown)} characters, more than half of the guide's {len(text)}")
        for fence in re.findall(r"^```.*?^```$", shown, re.M | re.S):
            if fence not in text:
                problems.append(f"baifai guide {path.name} prints an example that the guide doesn't have: {fence[:80]}")
        source = path.read_text()
        used = set(re.findall(r"\((?!@)([a-z_][a-z_0-9]*)", source))
        other = next(w for w in named if w not in used)
        about = baifai("guide", other)
        if not about.get("success") or f"`{other}" not in about.get("text", "") and f"`({other}" not in about.get("text", ""):
            problems.append(f"baifai guide {other} doesn't find what the guide says about it")
        first = re.search(r"^fn ([a-z_][a-z_0-9]*)\(", source, re.M)
        if first:
            one = baifai("guide", path, first.group(1))
            if not one.get("success") or len(one.get("text", "")) > len(shown) or len(one.get("text", "")) * 3 > len(text):
                problems.append(f"baifai guide {path.name} {first.group(1)}: {json.dumps(one)[:300]}")
    if problems:
        raise SystemExit("`baifai guide FILE` is wrong:\n  " + "\n  ".join(problems))
    print(f"baifai guide FILE: {len(sizes)} programs, {min(sizes)} to {max(sizes)} of {len(text)} characters")


if __name__ == "__main__":
    if sys.argv[1:] == ["--live"]:
        live()
    else:
        with ThreadPoolExecutor(1) as beside:
            command_too = beside.submit(check_command)
            check()
            command_too.result()
        check_profiles()
        check_short_guide()
        check_shorter()
        from diagnostic_fields import exercise
        with tempfile.TemporaryDirectory() as folder:
            result = exercise(CLI, Path(os.environ.get("BAIFAI_COMPILER") or GUEST).resolve(), Path(folder))
        print("E_RETURN record gaps:", result["unique"], "unique,", result["ambiguous"],
              "ambiguous,", result["unrelated"], "unrelated")
        import diagnostic_origin
        with tempfile.TemporaryDirectory() as folder:
            diagnostic_origin.exercise(CLI, Path(os.environ.get("BAIFAI_COMPILER") or GUEST).resolve(), Path(folder))
