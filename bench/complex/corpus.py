#!/usr/bin/env python3
"""Everyday Python as an acceptance corpus for `!brief`: development data only, never scored as a trial.

  corpus.py collect   ask each model once for plain Python (model calls)
  corpus.py check     compile every stored answer as `!brief` and compare results with Python
"""
import argparse, concurrent.futures as cf, copy, json, pathlib, subprocess, sys, tempfile, os
sys.dont_write_bytecode = True
from run import BAIFAI, COMMON, HERE, ROOT, ask, guide, lit, strip
DIR = HERE / "corpus"; FORCE = False
T = {
"json": ("Write json_fmt(s): parse JSON text (objects, arrays, strings without escapes, integers, true, false, null, any spaces between tokens) and return it with keys of every object sorted, no spaces. Return \"error\" for malformed text or trailing characters.",
  [('{"b": [1, -2, {"z":null,"a":true}], "a": "x y"}',), ("[]",), ("[1,]",), ("{}",), ('{"a" 1}',), (" 12 ",), ("[1 2]",), ('"q',), ("",), ('{"k":{"d":false,"c":[[],{}]}} x',)]),
"csvagg": ("Write csvagg(text): text is CSV with a header line, rows separated by \"\\n\". Fields may be quoted with double quotes, inside which commas are literal and \"\" means one quote. Columns are dept,name,pay (pay is an integer). Return a list of (dept, total pay, highest paid name) sorted by total descending then dept ascending; for equal pay the earlier row wins. Skip rows without exactly 3 fields or with a non-integer pay.",
  [("dept,name,pay\nx,al,5\ny,\"b, o\",9\nx,\"q\"\"r\",7\nbad,row\ny,zz,1x",), ("dept,name,pay",), ("dept,name,pay\na,p,3\nb,q,3\na,r,3\nb,s,3",)]),
"life": ("Write life(rows, n): rows are equal-length strings of \"#\" and \".\". Apply n generations of Conway's game of life on a torus (edges wrap) and return the rows. Stop early if a generation equals the previous one.",
  [([".....", "..#..", "..#..", "..#..", "....."], 1), (["....", ".##.", ".##.", "...."], 9), ([".#...", "..#..", "###..", ".....", "....."], 7)]),
"wrap": ("Write justify(text, width): split text into words and lay them out greedily in lines of exactly width characters, fully justified: extra spaces are spread evenly, leftmost gaps get one more when uneven. The last line and lines with a single word are left aligned and padded with spaces. Words longer than width are cut into pieces of width characters first. Return the list of lines.",
  [("the quick brown fox jumps over the lazy dog", 11), ("a", 3), ("", 5), ("abcdefghij kl m", 4), ("one two three four five six", 9)]),
"topo": ("Write build(deps): deps is a list of strings like \"app: lib util\" (target, then dependencies, possibly none after the colon). Return (levels, cycle): levels is a list of sorted lists of names where each name is in the earliest level after all its dependencies; names that only occur as dependencies count as targets without dependencies. cycle is the sorted list of names that can never be built.",
  [(["app: lib util", "lib: core", "util: core log"],), (["a: b", "b: a", "c:", "d: a c"],), ([],), (["x: x", "y:"],)]),
"poker": ("Write poker(hands): each hand is a string of 5 cards like \"TH 9H 8H 7H 6H\" (ranks 23456789TJQKA, suits CDHS). Return the list of indices of the best hand or hands (ties give several, ascending) under standard poker ranking; the ace may be low in A2345.",
  [(["TH 9H 8H 7H 6H", "AS AD AC AH 2D"],), (["AS 2D 3C 4H 5D", "2S 3D 4C 5H 6D"],), (["AS KD 3C 4H 5D", "AC KH 3D 4S 5C", "KS QD 3H 4D 5H"],), (["2S 2D 3C 3H 5D", "2C 2H 3S 3D 6D"],), (["2H 4H 6H 8H TH", "2S 2D 2C 3H 3D"],)]),
"sheet": ("Write sheet(cells): cells is a dict from a cell name to its text. Text is an integer like \"-4\", or a formula like \"=A1+B2-3\" made of integers and cell names joined by + and -. Return a dict from each name to its value as a string; an unknown cell or a cell that depends on an error gives \"#REF\", and every cell on or depending on a cycle gives \"#CYCLE\" (this wins over \"#REF\").",
  [({"A1": "4", "B2": "=A1+A1-3", "C": "=B2-A1+1"},), ({"A": "=B", "B": "=A+1", "C": "=A-Z", "D": "=Z", "E": "=D+1", "F": "7"},), ({},)]),
"decode": ("Write decode(s): expand nested repeats: \"3[a2[c]]\" means \"accaccacc\"; counts may have several digits, letters stand for themselves. Return (expanded text, depth of deepest nesting), or (\"\", -1) if brackets do not match or a \"[\" has no count.",
  [("3[a2[c]]",), ("abc",), ("2[ab]x10[z]",), ("[a]",), ("2[a",), ("a]",), ("",), ("2[2[2[q]w]e]",)]),
"booking": ("Write booking(rooms, reqs): rooms is a list of (name, capacity); reqs is a list of (id, people, start, end), handled in order. Assign each request to the smallest room that fits (ties by name) and is free for the whole half-open interval; if none is free but some room is big enough, the request may push out the already accepted conflicting bookings of one room if there is exactly one conflict there and it has fewer people; the pushed one is rejected for good. Return a sorted list of (room, start, end, id) and the sorted list of rejected ids.",
  [([("b", 4), ("a", 4), ("c", 10)], [(1, 3, 0, 5), (2, 4, 2, 4), (3, 2, 1, 3), (4, 9, 0, 9), (5, 11, 0, 1), (6, 4, 4, 6)]), ([], [(1, 1, 0, 1)])]),
"lru": ("Write lfu(cap, ops): simulate a cache with capacity cap in bytes. Each op is a string: \"set key size\" stores or replaces an entry of that size (ignored if size > cap), evicting least recently used entries until it fits; \"use key\" marks an entry as just used and counts a hit or a miss; \"del key\" removes it if present. Return (hits, misses, list of evicted keys in order, list of the remaining keys from least to most recently used).",
  [(10, ["set a 4", "set b 4", "use a", "set c 4", "use b", "del zz", "set a 9", "use a", "set big 11"]), (3, []), (5, ["set a 5", "del a", "use a", "set b 1", "set a 4", "use b", "set c 2"])]),
"tmpl": ("Write render(tpl, vars, lists): tpl contains {name} replaced from the string dict vars, and blocks {#name}...{/name} repeated for each string in lists[name] with {.} replaced by the item; blocks do not nest inside a block of the same name but may contain other blocks, where {.} means the innermost item. Unknown names give an empty string. Return the result.",
  [("Hi {who}!{#xs} <{.}:{who}>{/xs}{no}", {"who": "Al"}, {"xs": ["1", "2"]}), ("{#a}{.}[{#b}{.}{/b}{.}]{/a}", {}, {"a": ["x", "y"], "b": ["1", "2"]}), ("{#q}zz{/q}ok", {"q": "v"}, {})]),
"league": ("Write league(results): each result is \"home away 2-1\". Teams get 3 points for a win and 1 for a draw. Return lines \"pos. name points gf:ga\" ordered by points, goal difference, goals scored (all descending), then name; teams equal on points, difference and goals share the same position number and the next position skips. The name is padded with spaces to the longest name.",
  [(["ab c 2-1", "c dddd 0-0", "dddd ab 3-3"],), (["x y 1-1", "z w 1-1"],), ([],)]),
}
FN = {"wrap": "justify", "topo": "build", "json": "json_fmt", "lru": "lfu", "tmpl": "render"}


def collect(model, key):
    f = DIR / f"{model}-{key}.py"
    if f.exists(): return f"{f.name} kept"
    text, u = ask(model, COMMON + guide("python") + "\n" + T[key][0], "low")
    f.write_text(strip(text)); return f"{f.name} {u}"


def check(f):
    key = f.stem.split("-")[1]; code = f.read_text(); fn = FN.get(key, key); ns = {}
    try: exec(code, ns)
    except Exception as e: return f.stem, "python: " + repr(e)
    want = []
    for a in T[key][1]:
        try: want.append((a, ns[fn](*copy.deepcopy(a))))
        except Exception as e: want.append((a, None))
    src = "!brief m" + " dynamic" * FORCE + "\n" + code + "\n".join(f"test t{i}:{fn}({','.join(map(lit, a))})=={lit(w)}" for i, (a, w) in enumerate(want) if w is not None) + "\n"
    with tempfile.TemporaryDirectory() as d:
        p, o = pathlib.Path(d) / "a.bfc", pathlib.Path(d) / "a.bf"; p.write_text(src)
        env = {**os.environ, "BAIFAI_COMPILER": str(ROOT / "target/baifai/rebuilt.bf")}
        r = subprocess.run([BAIFAI, "--json", "--ai-brief", "assemble", str(p), str(o)], capture_output=True, text=True, env=env)
        if r.returncode:
            try: return f.stem, "; ".join(x["message"] for x in json.loads(r.stdout)["diagnostics"][:2])[:200]
            except Exception: return f.stem, (r.stdout + r.stderr)[:300]
        try: r = subprocess.run([BAIFAI, "--json", "--ai-brief", "run", str(o), "--no-cache", "--max-steps", "20000000", "--max-depth", "4000"], capture_output=True, text=True, env=env, timeout=30)
        except subprocess.TimeoutExpired: return f.stem, "timeout"
        j = json.loads(r.stdout)
        bad = [t["name"] + " " + (t.get("diagnostic") or {}).get("code", "") for t in j.get("tests", []) if t["status"] != "passed"]
        return f.stem, "" if j.get("tests") and not bad else ("differs: " + ", ".join(bad) if bad else json.dumps(j)[:200])


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("cmd"); p.add_argument("--dynamic", action="store_true"); a = p.parse_args(); FORCE = a.dynamic; DIR.mkdir(exist_ok=True)
    with cf.ThreadPoolExecutor(6) as ex:
        if a.cmd == "collect":
            for r in ex.map(lambda x: collect(*x), [(m, k) for m in ("sonnet", "haiku") for k in T]): print(r, flush=True)
        else:
            rs = list(ex.map(check, sorted(DIR.glob("*.py"))))
            for n, e in rs: print(f"{n:16} {e or 'ok'}")
            print(f"{sum(not e for _, e in rs)}/{len(rs)} unmodified Python programs accepted with equal results")
