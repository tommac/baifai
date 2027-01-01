"""What `tests/gate.py --may` believes: a receipt only for what it says, and only if GitHub built the same programs.

python3 -B tests/receipts.py [GATE]      GATE is the gate.py to judge, by default the one beside this file

It runs the real check in a small repository of its own, with a stand-in for `gh` that answers from files. Each case starts from a true receipt and
changes one thing. The true receipt has to pass, so a check that refuses everything fails here too. A test harness, not part of the product."""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
GATE = pathlib.Path(sys.argv[1] if sys.argv[1:] else ROOT / "tests/gate.py").resolve()
GH = '''#!/bin/sh
# `gh run list --workflow W --commit SHA …` and `gh run download ID -n digests -D FOLDER`
case "$1 $2" in
"run list") cat "$GH_SAYS/$4.$6" 2>/dev/null || echo "[]";;
"run download") for last; do :; done; [ -f "$GH_SAYS/digests.$3" ] || { echo "no artifact matches any of the names" >&2; exit 1; }
  mkdir -p "$last" && cp "$GH_SAYS/digests.$3" "$last/built.sha256";;
*) echo "gh $*: not expected" >&2; exit 2;;
esac
'''
PROGRAMS = ("target/cli/baifai", "target/dripstone/native", "target/baifai/rebuilt.bf")
wrong, count = [], 0


def digest(text): return hashlib.sha256(text.encode()).hexdigest()


with tempfile.TemporaryDirectory() as place:
    place = pathlib.Path(place).resolve(); repo, says, tools = place / "repo", place / "says", place / "bin"
    for folder in (repo / "tests", repo / "website", says, tools): folder.mkdir(parents=True)
    (tools / "gh").write_text(GH); (tools / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "CROSS_DIR"}
    env |= {"PATH": f"{tools}:{env['PATH']}", "GH_SAYS": str(says), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", *args], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()

    def commit(path, text):
        """A new commit in which the file has this text: its name, its tree, and GitHub's green checks and digests for it."""
        (repo / path).write_text(text); git("add", "-A"); git("commit", "-qm", path); sha = git("rev-parse", "HEAD")
        for n, name in enumerate(("quarantine.yml", "gate.yml")): github(sha, name, "success", f"{sha[:8]}{n}")
        (says / f"digests.{sha[:8]}0").write_text("".join(f"{digest(p)}  {p}\n" for p in PROGRAMS))
        return sha, git("rev-parse", "HEAD^{tree}")

    def github(sha, name, conclusion, run):
        (says / f"{name}.{sha}").write_text(json.dumps([{"databaseId": run, "status": "completed", "conclusion": conclusion, "url": f"https://example.invalid/{run}"}]))

    def true(sha, tree):
        return {"tree": tree, "commit": sha, "at": "2026-12-31 12:00 EST", "seconds": {name: 1 for name in parts}, "library": library,
                "programs": {"/elsewhere/target/release/baifai": digest("rust"), **{p: digest(p) for p in PROGRAMS}}}

    def expect(label, passes, sha, says_so=""):
        """--may for this commit has to end with this verdict, and a refusal has to name the reason."""
        global count
        count += 1; done = subprocess.run([sys.executable, "-B", "tests/gate.py", "--may", sha], cwd=repo, env=env, capture_output=True, text=True, timeout=120)
        reply = done.stdout + done.stderr
        if (done.returncode == 0) != passes or says_so not in reply or "Traceback" in reply:
            wrong.append(label); print(f"WRONG {label}: exit {done.returncode}, wanted {'a pass' if passes else f'a refusal with {says_so!r}'}\n      " + reply.strip()[-600:].replace("\n", "\n      "))

    git("init", "-q"); shutil.copy(GATE, repo / "tests/gate.py"); shutil.copy(ROOT / "website/build.py", repo / "website/build.py")
    library = re.search(r'^LIBRARY_REV = "([0-9a-f]{40})"', (repo / "website/build.py").read_text(), re.M)[1]
    listed = subprocess.run([sys.executable, "-B", "tests/gate.py", "--list"], cwd=repo, env=env, capture_output=True, text=True, check=True).stdout
    parts = [line.split()[0] for line in listed.splitlines()]
    receipts = repo / ".git/gate"; receipts.mkdir()
    old, new = commit("program", "one\n"), commit("program", "two\n")

    def put(value, tree=new[1]): (receipts / tree).write_text(value if isinstance(value, str) else json.dumps(value))

    expect("no receipt", False, new[0], "no receipt from this Mac")
    put(true(*new)); expect("a true receipt", True, new[0])

    # The three of the review of 2026-12-30
    put(""); expect("an empty receipt", False, new[0], "not a receipt")
    put(true(*old)); expect("the receipt of another tree", False, new[0], "another tree")
    changed = true(*new); changed["programs"]["target/baifai/rebuilt.bf"] = digest("another compiler"); put(changed)
    expect("a changed compiler digest", False, new[0], "target/baifai/rebuilt.bf")

    for label, value in (("no object", "[]"), ("an empty object", {}), ("cut off", json.dumps(true(*new))[:-9])): put(value); expect(label, False, new[0], "not a receipt")
    for field in true(*new):
        value = true(*new); del value[field]; put(value); expect(f"without {field}", False, new[0], "not a receipt")
    put({**true(*new), "commit": old[0]}); expect("a commit with another tree", False, new[0], "another tree")
    put({**true(*new), "commit": "0" * 40}); expect("a commit that isn't there", False, new[0], "another tree")
    put({**true(*new), "library": "0" * 40}); expect("another commit of the library", False, new[0], "library")
    for name in (parts[0], parts[-1]):
        value = true(*new); del value["seconds"][name]; put(value); expect(f"a run without the part {name}", False, new[0], name)
    value = true(*new); value["seconds"][parts[-1]] = None; put(value); expect("a part without a time", False, new[0], parts[-1])
    for path in PROGRAMS:
        value = true(*new); value["programs"][path] = digest("other"); put(value); expect(f"another {path}", False, new[0], path)
        value = true(*new); del value["programs"][path]; put(value); expect(f"without {path}", False, new[0], path)

    # What GitHub says counts as much as the receipt
    put(true(*new)); run = says / f"digests.{new[0][:8]}0"; kept = run.read_text()
    run.write_text(kept.replace(digest(PROGRAMS[2]), digest("other"))); expect("GitHub built another compiler", False, new[0], PROGRAMS[2])
    run.write_text(kept.splitlines(True)[0]); expect("GitHub names one program only", False, new[0], PROGRAMS[2])
    run.unlink(); expect("GitHub has no digests", False, new[0], "digests"); run.write_text(kept)
    for name in ("quarantine.yml", "gate.yml"):
        n = "01"[name == "gate.yml"]; github(new[0], name, "failure", f"{new[0][:8]}{n}"); expect(f"{name} failed", False, new[0], name); github(new[0], name, "success", f"{new[0][:8]}{n}")
    expect("all as it was", True, new[0])

    # A commit that changes only text may use the receipt of the tree before it, if that one is true
    text = commit("README.md", "words\n")
    expect("only text since a true receipt", True, text[0])
    for label, value in (("empty", ""), ("of another tree", true(*old)), ("with a changed compiler digest", changed)): put(value); expect(f"only text since a receipt that is {label}", False, text[0], "receipt")
    put(true(*new)); (receipts / text[1]).write_text(""); expect("an empty receipt beside a true one of the tree before", False, text[0], "not a receipt")
    (receipts / text[1]).unlink(); more = commit("program", "three\n"); expect("more than text since a true receipt", False, more[0], "no receipt from this Mac")

if wrong: sys.exit(f"receipts: {len(wrong)} of {count} wrong")
print(f"gate.py --may believes a true receipt and refuses {count - 3} others")
