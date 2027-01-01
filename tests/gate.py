#!/usr/bin/env python3
"""The gate before GitHub's main: every check there is, and a receipt for exactly the tree that passed.

    python3 -B tests/gate.py [PART ...]      all parts, or only these; only a run of all parts gives a receipt. refusals:1/3 is a third of a part.
                                             Parts named here use what target/ holds: name compiler and backend as well to build it anew
    python3 -B tests/gate.py --list          the parts, and what each one runs
    python3 -B tests/gate.py --linux         push this commit to a test branch, and wait for GitHub's checks on Linux
    python3 -B tests/gate.py --may SHA       may this commit go to GitHub's main? .githooks/pre-push asks this

`make gate` runs all parts. The tree must be committed, because the receipt names it. The receipts lie in the folder that all worktrees of this
repository share, so a commit that passed in one of them may be pushed from any. A receipt counts only if it names this tree, every part, the library
and the same programs that GitHub's Mac built from this commit (tests/receipts.py). A test harness, not part of the product.
"""
import ast, concurrent.futures as cf, fcntl, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGS = ROOT / "target/gate"
# RUST is the last command written in Rust, built from the tag v2.2.0 outside this repository (`make cross`): only the second command of the checks
# that compare two.
RUST = str(pathlib.Path(os.environ.get("CROSS_DIR") or pathlib.Path.home() / ".cache/baifai-cross/v2.2.0") / "target/release/baifai")
FREE, GUEST = "target/cli/baifai", "target/baifai/rebuilt.bf"
# What has the same bytes wherever it is built. The Quarantine Gate builds them too, and keeps their digests as its artifact `digests`.
BUILT = (FREE, "target/dripstone/native", GUEST)
LIBRARY_REV = re.compile(r'^LIBRARY_REV = "([0-9a-f]{40})"', re.M)
LIBRARY = LIBRARY_REV.search((ROOT / "website/build.py").read_text())[1]
WORKFLOWS = ("quarantine.yml", "gate.yml")
IMAGE = "postgis/postgis:17-3.5"  # any image for Linux on x86-64 with /bin/sh; none is fetched
WIDTH = int(os.environ.get("GATE_JOBS", "5"))
# Files that only the checks on GitHub read. A change to nothing else needs no new run here, if what it started from has a receipt.
PROSE = re.compile(r"evolution/(ITERATIONS\.md|DEMANDS\.md|demands/.*|ledger/.*|reports/.*)|website/(content/.*|ITERATIONS\.md)|(PLAN|TLDR|README)\.md|bench/.*\.md")

# The first two build what all others use, one after the other, and whatever more than one part would build: two makes would write into one file.
# Then the long ones start first.
BUILD = {"compiler": "make -j6 rebuild cross",
         "backend": "make -j4 target/dripstone/native_test target/dripstone/dripstone target/cli/2/transcript target/short/short target/short/short_lib.bf"}
PARTS = {
    "short": "make short-check",
    "library-baifai": f"python3 -B tests/gate.py --library {FREE}",
    "library-rust": f"python3 -B tests/gate.py --library {RUST}",
    "refusals": f"python3 -B tests/refusals.py {FREE} {RUST}",
    "programs": "make target/short/short && python3 -B tests/programs.py",
    "slips": f"python3 -B tests/controls.py {FREE} {RUST} && make wrong-provers && python3 -B tests/slips.py {FREE} {RUST} -n 17000",
    "engines": "python3 -B tests/judge.py -n 120 && python3 -B tests/judge_truth.py && python3 -B tests/engines.py -n 400",
    "pythons": "make pythons-check",
    "commands": "make cli-check WRITERS=10",
    "dripstone": "make dripstone-check",
    "native": "make backend-check",
    "files": "make files-check",
    "linux": "make zero-linux && python3 -B tests/gate.py --container && python3 -B tests/engines.py --linux -n 200",
    "machine": "python3 -B os/verify.py",
    "receipts": "python3 -B tests/receipts.py",
}


def git(*args, cwd=ROOT): return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
def digest(path): return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
def receipt(tree): return pathlib.Path(git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "gate" / tree


def committed():
    """The tree of HEAD, if nothing in the folder differs from it."""
    if changed := git("status", "--porcelain", "--untracked-files=no"): sys.exit(f"commit first, the receipt names a tree:\n{changed}")
    return git("rev-parse", "HEAD^{tree}")


def run(name, command):
    start, log = time.time(), LOGS / f"{re.sub('[:/]', '-', name)}.log"
    with open(log, "w") as out: code = subprocess.run(command, shell=True, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out, stderr=out).returncode
    took = round(time.time() - start)
    with threading.Lock(): print(f"{'ok  ' if code == 0 else 'FAIL'} {name:15} {took:4} s" + ("" if code == 0 else f"   {log.relative_to(ROOT)}"), flush=True)
    if code: print("".join("       " + line for line in log.read_text(errors="replace").splitlines(True)[-12:]), flush=True)
    return code == 0, took


def turn():
    """One gate at a time on this Mac: two at once take more than twice as long, and what has a time limit fails."""
    path = receipt("turn"); path.parent.mkdir(exist_ok=True); held = open(path, "a+")
    try: fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        held.seek(0); print(f"waiting until another gate has ended: {held.read().strip()}", flush=True); fcntl.flock(held, fcntl.LOCK_EX)
    held.truncate(0); held.write(f"{ROOT}, since {time.strftime('%H:%M')}\n"); held.flush(); return held   # free again when this program ends, however it ends


def gate(only):
    PARTS.update({n: f"{PARTS['refusals']} --shard {n[9:]}" for n in only if re.fullmatch(r"refusals:\d+/\d+", n)})
    if unknown := set(only) - set(BUILD) - set(PARTS): sys.exit(f"no such part: {', '.join(sorted(unknown))}")
    tree = committed(); LOGS.mkdir(parents=True, exist_ok=True); held = None if only else turn(); start, seconds, failed = time.time(), {}, []
    if unbuilt := [name for name in BUILD if only and name not in only]: print(f"not built anew, so what target/ holds is checked: {', '.join(unbuilt)}", flush=True)
    for name, command in BUILD.items():
        if only and name not in only: continue
        ok, seconds[name] = run(name, command)
        if not ok: sys.exit(1)
    chosen = {n: c for n, c in PARTS.items() if not only or n in only}
    with cf.ThreadPoolExecutor(WIDTH) as pool:
        for name, (ok, took) in zip(chosen, pool.map(lambda n: run(n, chosen[n]), chosen)):
            seconds[name] = took
            if not ok: failed.append(name)
    print(f"{len(seconds) - len(failed)} of {len(seconds)} parts passed in {round(time.time() - start)} s")
    if failed: sys.exit(1)
    if only: return
    if committed() != tree: sys.exit("the tree changed during the run, so there is no receipt")
    path = receipt(tree); path.parent.mkdir(exist_ok=True); new = path.with_suffix(".new")
    new.write_text(json.dumps({"tree": tree, "commit": git("rev-parse", "HEAD"), "at": time.strftime("%Y-%m-%d %H:%M %Z"), "seconds": seconds, "library": LIBRARY,
                               "programs": {p: digest(p) for p in (RUST, *BUILT)}}, indent=1) + "\n"); new.rename(path)
    print(f"receipt: {path}")


def library(program, record=False):
    """Every program of the code library, at the commit that the site shows: the ids and proofs of tests/library.txt. That is what 2.2.0 says, and it stays.
    What our prover proves beyond it stands in tests/library_newer.txt, so that no program becomes proven without being read."""
    here = pathlib.Path(os.environ.get("BAIFAI_LIBRARY_REPO") or next((p / "baifai-library" for p in ROOT.parents if (p / "baifai-library/.git").exists()), "nowhere"))
    if not (here / ".git").exists(): sys.exit("the code library is missing: clone tommac/baifai-library beside this repository, or name it in BAIFAI_LIBRARY_REPO")
    place = LOGS / ("library-" + pathlib.Path(program).parent.name); shutil.rmtree(place, ignore_errors=True); place.mkdir(parents=True)
    pack = subprocess.run(["git", "archive", LIBRARY], cwd=here, capture_output=True, check=True).stdout
    subprocess.run(["tar", "x", "-C", place], input=pack, check=True)
    done = subprocess.run([sys.executable, "-B", "tools/verify.py"], cwd=place, stdin=subprocess.DEVNULL,
                          env={**os.environ, "BAIFAI_ROOT": str(ROOT), "BAIFAI": str(ROOT / program), "BAIFAI_COMPILER": str(ROOT / GUEST), "PATH": "/usr/bin:/bin"})
    rows = {p["path"]: f'{p["program_id"]} {p["tier"]}' for p in json.loads((place / "verified.json").read_text())["programs"]}
    known, newer, ours = ROOT / "tests/library.txt", ROOT / "tests/library_newer.txt", (ROOT / program).resolve() == (ROOT / FREE).resolve()
    if record and not ours: known.write_text(f"{LIBRARY}\n" + "".join(f"{path} {row}\n" for path, row in sorted(rows.items())))
    first, *lines = known.read_text().splitlines(); old = dict(line.split(" ", 1) for line in lines)
    if first != LIBRARY: sys.exit(f"tests/library.txt is about another commit of the library, {first}: `python3 -B tests/gate.py --library {RUST} --record`")
    if ours:
        if record: newer.write_text("".join(f"{path} {row}\n" for path, row in sorted(rows.items()) if old.get(path) != row))
        more = dict(line.split(" ", 1) for line in newer.read_text().splitlines())
        if odd := [path for path, row in more.items() if not row.endswith(" proven") or old.get(path) != row[:-len("proven")] + "tested"]: sys.exit(f"{newer.name} may only name programs that were tested and are proven now: {odd}")
        old.update(more)
    differ = sorted(p for p in old.keys() | rows.keys() if old.get(p) != rows.get(p))
    print(f"{program}: {len(rows)} programs, {sum(row.endswith(' proven') for row in rows.values())} proven, {len(differ)} other than recorded")
    for path in differ[:20]: print("  ", path, "| recorded:", old.get(path), "| now:", rows.get(path))
    if done.returncode or differ or not rows: sys.exit(1)
    if not record and ours:
        subprocess.run([sys.executable, "-B", "tests/guarantee_coverage.py", FREE, GUEST],
                       cwd=ROOT, check=True)


def container():
    """The command for Linux on x86-64, in a container without network. Real hardware is GitHub's part."""
    if subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True).returncode: return print("no container here, only GitHub's machines run this")
    place = LOGS / "linux"; shutil.rmtree(place, ignore_errors=True); place.mkdir(parents=True)
    built = [f"target/cli/linux-x86_64/{name}" for name in ("baifai", "transcript", "native", "native_linux.bf")]
    for path in (*built, GUEST, "tests/part.txt", *(f"tests/{f.name}" for f in (ROOT / "tests").glob("silent*.txt"))): shutil.copy(ROOT / path, place)
    # On a Mac with Apple silicon the container translates the programs, and a program that starts with its input closed finds its own file there.
    sessions = re.split(r"(?m)^(?==== )", (ROOT / "tests/native.txt").read_text())
    (place / "native.txt").write_text("".join(s for s in sessions if not s.startswith("=== a server needs both of its functions, and an input\n")))
    replay = (f"cp -r /w /tmp/t && cd /tmp/t && export BAIFAI_COMPILER=$PWD/{pathlib.Path(GUEST).name} N=$PWD/native R=$PWD/native_linux.bf && "
              "./transcript silent*.txt -- $PWD/baifai && ./transcript native.txt part.txt -- $PWD/baifai")
    sys.exit(subprocess.run(["docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none", "--user", "1000:1000", "-v", f"{place}:/w:ro", "--entrypoint", "/bin/sh", IMAGE, "-c", replay], stdin=subprocess.DEVNULL).returncode)


def github(sha):
    """What GitHub's checks say about this commit: for each workflow the newest run."""
    out = {}
    for name in WORKFLOWS:
        found = subprocess.run(["gh", "run", "list", "--workflow", name, "--commit", sha, "--limit", "1", "--json", "databaseId,status,conclusion,url"], cwd=ROOT, capture_output=True, text=True)
        rows = json.loads(found.stdout or "[]") if found.returncode == 0 else []
        out[name] = rows[0] if rows else None
    return out


def linux():
    committed(); sha = git("rev-parse", "HEAD"); branch = f"check/{sha[:12]}"
    subprocess.run(["git", "push", "origin", f"{sha}:refs/heads/{branch}"], cwd=ROOT, check=True)
    for _ in range(120):
        time.sleep(30); state = github(sha)
        if all(r and r["status"] == "completed" for r in state.values()): break
    for name, r in state.items(): print(name, (r["conclusion"] or r["status"]) + " " + r["url"] if r else "never started")
    if any(not r or r["conclusion"] != "success" for r in state.values()): sys.exit(1)
    subprocess.run(["git", "push", "origin", "--delete", branch], cwd=ROOT, check=True)


def built(run):
    """The digests of the programs that GitHub's Mac built in this run of the Quarantine Gate."""
    with tempfile.TemporaryDirectory() as place:
        subprocess.run(["gh", "run", "download", str(run), "-n", "digests", "-D", place], cwd=ROOT, capture_output=True)
        file = pathlib.Path(place) / "built.sha256"
        return {path: value for value, path in (line.split(None, 1) for line in file.read_text().splitlines())} if file.exists() else {}


def fault(path, there):
    """Why this file is no receipt of a whole run on the tree that it is named after, or None. $there: the digests of what GitHub built."""
    tree, hexes = path.name, re.compile("[0-9a-f]{64}")
    try: r = json.loads(path.read_text())
    except (OSError, ValueError): return "it is not a receipt"
    if not isinstance(r, dict) or set(r) != {"tree", "commit", "at", "seconds", "library", "programs"} or not all(isinstance(r[k], dict) for k in ("seconds", "programs")):
        return "it is not a receipt"
    of = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{r['commit']}^{{tree}}"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if r["tree"] != tree or of != tree: return "it is about another tree"
    # The parts that this tree itself has, not those of the folder that asks
    sets = {n.targets[0].id: n.value for n in ast.parse(git("show", f"{tree}:tests/gate.py")).body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)}
    names = {k.value for name in ("BUILD", "PARTS") for k in sets[name].keys}
    if odd := sorted(names ^ set(r["seconds"]) | {n for n, s in r["seconds"].items() if type(s) is not int or s < 0}): return f"it doesn't show a whole run: {', '.join(odd)}"
    if r["library"] != LIBRARY_REV.search(git("show", f"{tree}:website/build.py"))[1]: return "it is about another commit of the library"
    if odd := [p for p in BUILT if p not in r["programs"]] + [p for p, d in r["programs"].items() if not isinstance(d, str) or not hexes.fullmatch(d)]: return f"no digest of {', '.join(odd)}"
    if there and (odd := [p for p in BUILT if there.get(p) != r["programs"][p]]): return f"GitHub built other bytes from this commit: {', '.join(odd)}"


def may(sha):
    """The two halves of the gate for one commit: a true receipt from here, and GitHub's checks, which build the same programs."""
    sha = git("rev-parse", "--verify", f"{sha}^{{commit}}")   # GitHub knows a commit only by its whole name
    tree, missing, there = git("rev-parse", f"{sha}^{{tree}}"), [], {}
    for name, r in github(sha).items():
        if not r or r["conclusion"] != "success": missing.append(f"GitHub's {name}: {r['url'] + ' ' + (r['conclusion'] or r['status']) if r else 'never ran'}: `make gate-linux`")
        elif name == "quarantine.yml" and not (there := built(r["databaseId"])): missing.append(f"GitHub's {name}: {r['url']} has no digests of what it built")
    kept = [receipt(tree)]
    if not kept[0].exists():
        def near(old):
            changed = subprocess.run(["git", "diff", "--name-only", "--no-renames", old.name, tree], cwd=ROOT, capture_output=True, text=True)
            return changed.returncode == 0 and all(PROSE.fullmatch(f) for f in changed.stdout.splitlines())
        kept = sorted((p for p in receipt("x").parent.glob("*") if re.fullmatch("[0-9a-f]{40}", p.name)), key=lambda p: -p.stat().st_mtime)[:30]
        kept = [p for p in kept if near(p)]
    faults = [fault(p, there) for p in kept]
    if not faults: missing.insert(0, "no receipt from this Mac: check it out, then `make gate`")
    elif None not in faults: missing.insert(0, f"the receipt {kept[0]} doesn't count: {faults[0]}. `make gate` writes a new one")
    if missing: sys.exit(f"{sha[:12]} may not go to GitHub's main yet:\n  " + "\n  ".join(missing))
    print(f"{sha[:12]} has passed the gate")


if __name__ == "__main__":
    first, *rest = sys.argv[1:] or [""]
    if first == "--list": print("\n".join(f"{n:15} {c}" for n, c in {**BUILD, **PARTS}.items()))
    elif first == "--library" and rest[1:] in ([], ["--record"]): library(rest[0], len(rest) == 2)
    elif first == "--container": container()
    elif first == "--linux": linux()
    elif first == "--may" and len(rest) == 1: may(rest[0])
    elif first.startswith("-"): sys.exit(__doc__)
    else: gate(sys.argv[1:])
