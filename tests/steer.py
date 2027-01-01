"""Does the check before a release (evolution/steer.bfc) let a release out only when its decisions are made? In a small repository of its own, with the
compiler's real lists of words and a library beside it. Every case gets a copy of that repository, so they run at the same time.

python3 -B tests/steer.py STEER"""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STEER = Path(sys.argv[1]).resolve()
WHY = "costs more tokens than it saves"
LIST = "first met 9 One\nsecond open 8 Two\nthird open 7 Three\nfourth open 6 Four\nfifth open 5 Five\n"
BUILT = LIST.replace("fourth open", "fourth met")
CHOICE = f"demand second rejected 8 {WHY}\ndemand third rejected 7 {WHY}\ndemand fourth built\n"
# Twenty words in the library and in the programs, so that the count isn't refused as one that found nothing.
WORDS = "(+ 1 2) (- 1 2) (* 1 2) (/ 4 2) (% 4 2) (== 1 2) (!= 1 2) (< 1 2) (> 1 2) (<= 1 2) (>= 1 2) (& a b) (| a b) (! a) (if a b c) (let a b) (match a b) (case a b) (ok 1) (err 1) (some 1) (tup 1 2)"


def driver(version):
    return {"toolchain/driver.bfc": f'!bf2 driver\nfn VERSION()->S:"{version}"\nfn f()->I:{WORDS}\n'}


with tempfile.TemporaryDirectory(dir=ROOT / "target") as temp:
    work = Path(temp)
    tree, library = work / "tree", work / "library"
    # The user's own settings of git must not matter, and nothing in here may reach the repository around it.
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
           "GIT_CEILING_DIRECTORIES": temp, "BAIFAI_LIBRARY_REPO": str(library)}
    for who in ("AUTHOR", "COMMITTER"):
        env |= {f"GIT_{who}_NAME": "test", f"GIT_{who}_EMAIL": "test@localhost"}

    def git(*args, at=tree):
        return subprocess.run(["git", *args], cwd=at, env=env, check=True, capture_output=True, text=True).stdout.strip()

    def put(files, at):
        for name, text in files.items():
            path = at / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)

    def commit(files, on=None, at=tree):
        if on:
            git("checkout", "-q", "--detach", on, at=at)
        put(files, at)
        git("add", "-A", at=at)
        git("commit", "-q", "-m", "test", at=at)
        return git("rev-parse", "HEAD", at=at)

    for at in (tree, library):
        at.mkdir()
        git("init", "-q", at=at)
    page = commit({"01_first/a.bfc": f"!bf2 a\n; (scan\nfn f()->I:{WORDS}\n"}, at=library)
    compact, prefix = ((ROOT / "toolchain" / name).read_text() for name in ("compact.bfc", "bf2p.bfc"))
    last = commit({"toolchain/compact.bfc": compact, "toolchain/bf2p.bfc": prefix, **driver("7.1.0"), "website/build.py": f'LIBRARY_REV = "{page}"\n',
                   "tests/refusals.txt": "a refused E_TYPE\nb repaired, then E_TYPE\nc accepted " + "0" * 64 + "\n", "tests/old.py": "pass\n",
                   "evolution/releases/7.1.0.txt": "demand first built\n", "evolution/releases/next.txt": "demand second built\n"})
    numbers = subprocess.run([STEER, "numbers", last], cwd=tree, env=env, capture_output=True, text=True).stdout
    keep = "".join(f"word {w} keep a program outside the counted ones uses it\n" for w in numbers.split("last release): ")[1].split(".\n")[0].split())
    new = commit(driver("7.2.0"), last)
    good = commit({"evolution/releases/7.2.0.txt": keep + CHOICE}, new)
    gone = commit({"tests/old.py": None}, good)
    moved = commit({"evolution/releases/7.2.0.txt": keep + CHOICE + "test tests/old.py its cases are in tests/new.py now\n"}, gone)
    changed = commit({"evolution/releases/7.1.0.txt": "demand first built\ndemand fifth built\n"}, good)
    word = commit({"toolchain/compact.bfc": compact.replace("fn is_operator(S)->B:", 'fn is_operator(S)->B:\n  ; "frobnicate"', 1)}, good)
    unpinned = commit({"website/build.py": 'LIBRARY_REV = "' + "1" * 40 + '"\n'}, good)
    repair = commit(driver("7.1.1"), last)
    # The newer record is the one that counts, and 7.10 is newer than 7.9.
    tenth = commit({**driver("7.11.0"), "evolution/releases/7.9.0.txt": f"demand second rejected 5 {WHY}\n", "evolution/releases/7.10.0.txt": f"demand second rejected 8 {WHY}\n"}, good)

    # what, the commit, the list of demands, the exit code, every text in what it says (one that begins with "!" must not be there), and what differs
    CASES = [
        ("nothing decided", new, LIST, 1, ("demand second is number 1 of", "demand third is number 2", "demand fourth is number 3", "!demand fifth",
                                          "no counted program uses these words", " scan ", "! fold "), {}),
        ("everything decided", good, BUILT, 0, ("- Refusals: of 3", "- Built: demand `fourth`.", "- Rejected: demand `third` with a count of 7: costs", "!The word"), {}),
        ("another version than the command's", good, BUILT, 1, ("the command calls itself 7.2.0, not 7.3.0",), {"version": "7.3.0"}),
        ("called built and not met", good, LIST, 1, ("demand fourth is called built, and its program says that it isn't met",), {}),
        ("a repaired fault that is back", good, BUILT.replace("first met", "first open"), 1, ("demand first was built in an earlier release and is no longer met",), {}),
        ("a list that lost its demands", good, "first met 9 One\nfourth met 6 Four\n", 1, ("the list has no demand second", "fewer than three demands"), {}),
        ("no list", good, None, 1, ("cannot read the list of demands",), {}),
        ("a change that isn't committed", good, BUILT, 1, ("the working tree is not what was committed",), {"files": {"tests/refusals.txt": "x\n"}}),
        ("a test that is gone", gone, BUILT, 1, ("the test tests/old.py is gone",), {}),
        ("a test that moved", moved, BUILT, 0, ("- The test `tests/old.py` went: its cases are in",), {}),
        ("a changed record", changed, BUILT, 1, ("a record of an earlier release has changed",), {}),
        ("a new word that no program uses", word, BUILT, 1, ("the word frobnicate is new",), {}),
        # A repair release decides nothing, and what waits in next.txt counts for nothing.
        ("a repair release", repair, LIST, 0, ("- Refusals",), {"version": "7.1.1"}),
        ("a repair that met a demand", repair, LIST.replace("second open", "second met"), 1, ("demand second is met: add the line `demand second built`",), {"version": "7.1.1"}),
        ("the newest of two records", tenth, BUILT, 1, ("demand fifth is number 1", "!demand second"), {"version": "7.11.0"}),
        ("a last release that isn't in it", good, BUILT, 1, ("the last release is not part of HEAD",), {"last": repair}),
        ("a last release that doesn't exist", good, BUILT, 1, ("failed: ",), {"last": "0" * 40}),
        ("a library without the commit", unpinned, BUILT, 1, ("failed: ",), {}),
        ("no library", good, BUILT, 1, ("failed: ",), {"library": str(work / "nothing")}),
    ]

    def check(numbered):
        number, (label, at, demands, code, texts, more) = numbered
        copy, listed = work / f"copy{number}", work / f"list{number}.txt"
        git("clone", "-q", "--shared", "--no-checkout", str(tree), str(copy), at=work)
        # A clone has only what a branch reaches, but --shared lets it see every object of the other.
        git("checkout", "-q", "--detach", at, at=copy)
        put(more.get("files", {}), copy)
        if demands is not None:
            listed.write_text(demands)
        ran = subprocess.run([STEER, "release", more.get("version", "7.2.0"), more.get("last", last), str(listed)], cwd=copy, capture_output=True, text=True,
                             timeout=120, env={**env, "BAIFAI_LIBRARY_REPO": more.get("library", str(library))})
        said = ran.stdout + ran.stderr
        bad = ran.returncode != code or any((t[1:] in said) if t.startswith("!") else (t not in said) for t in texts)
        return bad, f"{'WRONG' if bad else 'ok   '} {label}" + (f": exit {ran.returncode}, expected {code}\n{said[:3000]}" if bad else "")

    bad = [t for t in ("of 3 program versions", "2 are still refused (2 at the last release)", "0 become right", "1 are accepted (1)", " scan ", "Lines added since: .") if t not in numbers]
    with ThreadPoolExecutor(4) as pool:
        results = [(bool(bad), f"{'WRONG' if bad else 'ok   '} the numbers of a commit beside itself" + (f": {bad} not in\n{numbers}" if bad else "")), *pool.map(check, enumerate(CASES))]

for _, line in results:
    print(line)
wrong = sum(bad for bad, _ in results)
print(f"{len(results)} cases, {wrong} wrong")
sys.exit(wrong > 0)
