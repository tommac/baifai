"""What it costs an agent to understand programs: it predicts the results of calls and can't run anything. A test harness.

  reading.py run DIR [--model M] [--mode one|all]     runs/DIR gets one file for each question sheet
  reading.py score DIR

Mode one: a sheet has one program and three calls. Mode all: it has the nine programs and one call for each. The Python is as tight
as the short program (see count.py). The short form always comes with its whole guide, so learning it is charged each time.
"""
import argparse, ast, collections, concurrent.futures as cf, json, math, os, random, re, statistics as st, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent)); sys.path.insert(0, str(HERE))
import pairs as p  # noqa: E402
from more import MORE  # noqa: E402
from run import ask  # noqa: E402

RUNS, TIGHT = HERE.parent / "runs", Path(os.environ.get("TIGHT", Path.home() / "code/baifai-python-reference/short"))
NAMES = sorted(f.stem for f in HERE.glob("*.b"))
ASK = "{guide}{code}\n\nWhat do these calls give? Work it out by reading; nothing can be run.\n\n{calls}\n\nReply with only a JSON array that has one answer for each call, in order. Write lists, tuples and records as arrays, maps as objects, and \"error\" where a call fails."


def plain(x):
    """An answer without the differences between JSON and Python."""
    if isinstance(x, (list, tuple)): return [plain(v) for v in x]
    if isinstance(x, dict): return {str(k): plain(v) for k, v in x.items()}
    return x


def questions(name):
    """Calls that run at most 300 lines and give less than 100 characters, in a fixed random order: (Python, short, answer)."""
    source, g = p.python(name); out = []; steps = [0]
    def count(*_): steps[0] += 1; return count
    for c in re.findall(r"^# >>> (.*)$", source, re.M) + MORE.get(name, []):
        steps[0] = 0; sys.settrace(count)
        try: want = eval(c, g)
        except (ValueError, KeyError, IndexError, TypeError): want = "error"
        finally: sys.settrace(None)
        want = plain(p.py(want))
        s = re.sub(r'\(\((".*?")\)\)', r"([\1])", re.sub(r'(["\w)]):', r"\1", c).replace("True", "true").replace("False", "false"))
        if len(json.dumps(want)) < 100 and "None" not in c and steps[0] <= 300: out.append((c, s, want))
    random.Random(name).shuffle(out)
    return out


def sheets(mode):
    q = {n: questions(n) for n in NAMES}
    if mode == "one": return [(n, [n], q[n][:3]) for n in NAMES]
    return [(f"all{i}", NAMES, [q[n][i % len(q[n])] for n in NAMES]) for i in range(3)]


def run(a, arm, sheet):
    key, names, qs = sheet; f = RUNS / a.dir / f"reading-{a.model}-{arm}-{key}.json"
    if f.exists(): return
    if arm == "short": code = "\n\n".join((HERE / f"{n}.b").read_text().strip() for n in names); guide = (HERE.parents[2] / "docs/SHORT_REFERENCE.md").read_text() + "\n---\n\n"
    else: code = "\n\n".join(f"# {n}\n" + p.bare((TIGHT / f"{n}.py").read_text()).strip() for n in names); guide = ""
    prompt = ASK.format(guide=guide, code=code, calls="\n".join(f"{i}. {q[arm == 'short']}" for i, q in enumerate(qs, 1)))
    text, u = ask(a.model, prompt, a.effort, "You are a careful programmer.")
    try: got = json.loads(text[text.index("["):text.rindex("]") + 1])
    except ValueError: got = []
    right = [i < len(got) and plain(got[i]) == q[2] for i, q in enumerate(qs)]
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"model": a.model, "effort": a.effort, "arm": arm, "sheet": key, "right": right, "usage": u, "prompt": prompt, "want": [q[2] for q in qs], "reply": text}, indent=1, ensure_ascii=False) + "\n")
    print(a.model, arm, key, f"{sum(right)} of {len(right)} right", u, flush=True)


def score(d):
    rs = [json.loads(f.read_text()) for f in sorted((RUNS / d).glob("reading-*.json"))]
    for model in sorted({r["model"] for r in rs}):
        for many in (False, True):
            by = collections.defaultdict(dict)
            for r in rs:
                if r["model"] == model and r["sheet"].startswith("all") == many: by[r["arm"]][r["sheet"]] = r
            if len(by) < 2: continue
            print(f"\n{model}, {'nine programs' if many else 'one program'} on a sheet: means\n  arm     sheets  right        input  output  of it thinking  input + 5 x output")
            for arm, t in by.items():
                v = list(t.values()); m = lambda g: st.mean(map(g, v))
                print(f"  {arm:7} {len(v):5} {sum(sum(r['right']) for r in v):4} of {sum(len(r['right']) for r in v):3} {m(lambda r: r['usage']['input']):8.0f} {m(lambda r: r['usage']['output']):7.0f} {m(lambda r: r['usage']['thinking'] or 0):12.0f} {m(lambda r: r['usage']['input'] + 5 * r['usage']['output']):16.0f}")
            both = sorted(set(by["short"]) & set(by["python"]))
            for what, g in (("input", lambda u: u["input"]), ("output", lambda u: u["output"]), ("all tokens", lambda u: u["input"] + u["output"]), ("input + 5 x output", lambda u: u["input"] + 5 * u["output"])):
                x = [math.log(g(by["short"][k]["usage"]) / g(by["python"][k]["usage"])) for k in both]
                print(f"  short against python, {what}: {100 * (math.exp(st.mean(x)) - 1):+.1f}%, lower on {sum(v < 0 for v in x)} of {len(x)}")


if __name__ == "__main__":
    c = argparse.ArgumentParser(); c.add_argument("cmd"); c.add_argument("dir"); c.add_argument("--model", default="sonnet"); c.add_argument("--mode", default="one"); c.add_argument("--effort", default="low"); a = c.parse_args()
    if a.cmd == "score": sys.exit(score(a.dir))
    with cf.ThreadPoolExecutor(3) as ex: list(ex.map(lambda t: run(a, *t), [(arm, s) for s in sheets(a.mode) for arm in ("python", "short")]))
