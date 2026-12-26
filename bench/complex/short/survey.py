"""Larger Python programs by authors who know nothing of BAIFAI: does the short form give the same answers as CPython? A test harness.

  survey.py A --dir D [--jobs 6]     40 programs for the topics of group A, made once and kept; then each is run as it stands, in the short
                                     spelling, and put together again from its parts, and every answer is compared with CPython's

A difference is a gap of the language, found without an agent's work on it. None of the topics may be used in a trial."""
import argparse, concurrent.futures as cf, json, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(HERE), str(HERE.parent)]
import change as c  # noqa: E402
import modules  # noqa: E402
import trial as t  # noqa: E402

TOPICS = {"A": ["a car rental desk", "a tide table and harbour planner", "a recipe book with units", "a file system in memory", "a bank's loan book", "an elevator controller", "a language's tokenizer and parser", "a poker hand ranker and pot splitter",
    "a school timetable", "a text formatter with paragraphs and lists", "a stock ledger with lots and gains", "a graph toolkit: paths, cycles, components", "a calendar with repeating events", "a chess board: moves and checks", "a regular expression engine", "a library of matrices with fractions",
    "a mail sorter with rules", "a museum's tickets and tours", "a small stack machine and its assembler", "a diff and patch tool", "a train timetable search", "a tax form with brackets and credits", "a crossword filler", "a JSON-like parser and printer",
    "a hospital's beds and shifts", "a game of life with patterns", "a template language", "a shopping cart with coupons", "a priority job queue simulator", "a molecule and reaction calculator", "a music score: notes, bars, transposition", "a map of regions: borders and areas",
    "a password policy and strength report", "a bus fleet and its maintenance", "a text search index with ranking", "a dice game with a strategy", "a unit converter with compound units", "a voting system with several methods", "a log analyser with sessions", "a cellular network planner"],
    "B": ["a theatre's seating and sales", "a parking garage with tariffs", "a genealogy chart with relationship names", "a sudoku solver with explanations", "a barcode and check digit toolkit", "a CSV reader, writer and pivot table", "a sports league with fixtures", "a scheduler for machines and jobs",
    "a cache with several eviction rules", "a robot on a grid with commands", "a parser and evaluator for boolean formulas", "a pharmacy: doses and interactions", "a text adventure's world and inventory", "a calculator of loan and mortgage plans", "a card game with tricks", "a table layout engine for plain text",
    "an ini and property file reader with includes", "a polynomial and rational function toolkit", "a shipping cost estimator with zones", "a state machine builder and simulator", "an expression simplifier and differentiator", "a warehouse picking route planner", "a quiz with scoring rules", "a colour palette toolkit",
    "a version constraint resolver", "a spell checker with suggestions", "a bracket tournament with seeds", "a water network: tanks and pipes", "a payroll period with overtime", "a roman, binary and mixed base converter", "a union of time intervals and free slots", "a Huffman and run-length codec",
    "a household budget with categories", "a URL router and query string parser", "a bitmap image with drawing operations", "a knowledge base with rules and queries", "a tokenizer and indenter for source code", "a survey analyser with cross tables", "a route planner over timetables", "a garden plot rotation planner"],
    "C": ["a brewery's batches and recipes", "an airline's seats and upgrades", "a language quiz with declensions", "a Markdown to HTML converter", "a query language over lists of records", "a set of geometry shapes and their overlaps", "a loyalty programme with points and tiers", "a tiny interpreter with functions and closures",
    "a wedding's guests and tables", "a tax calendar and deadlines", "a scoreboard for a bowling game", "a maze maker and solver with fixed seeds", "a stock of spare parts with reorder rules", "a text wrapper and hyphenator", "a permissions system with roles and groups", "a bill of materials with cost roll-up",
    "a chemistry lab's samples and tests", "a phone book with fuzzy search", "a dependency graph and build order", "a calculator for time zones and shifts", "an insurance quote with rules", "a cipher toolkit", "a translator of numbers to words", "a sensor network with alarms",
    "a playlist maker with constraints", "a bank statement reconciler", "a linear equations solver with exact numbers", "a gym's classes and memberships", "a schema validator for nested data", "a trie and autocomplete toolkit", "an undo and redo text buffer", "a hotel chain's price rules",
    "a delivery drone's routes and battery", "a statistics report with quartiles", "a turn based battle game", "a config merger with overrides", "a course catalogue with prerequisites", "a genome string toolkit", "an event bus with filters", "a meal planner with nutrition"]}
PLAIN = ("Write one realistic Python module of about 200 lines: {}. {} Any part of the standard library that needs no input, output, randomness, clock or files. Five or six public functions, "
         "called with literal arguments, are the way in. No comments, docstrings, tests or type annotations. Reply with only the source.")
KINDS = ["Plain functions over dicts, lists, tuples, strings and numbers.", "Behind the functions two to four classes with methods do the work."]
CALLS = ("{}\nWrite twelve calls of the public functions of this module, with literal arguments, that together reach as many of its rules as possible; two of them fail. "
         'Reply with only a JSON array of texts, each a Python expression.')


def make(a, i, topic):
    f = t.RUNS / a.dir / f"survey-{a.group}-{i:02}.json"; model = ("opus", "sonnet")[i // 2 % 2]
    if not f.exists():
        text, u = t.ask(model, PLAIN.format(topic, KINDS[i % 2]), "low", "You are an experienced programmer."); source = modules.code(text); said, u2 = t.ask(model, CALLS.format(source), "low", "You are an experienced programmer.")
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text(json.dumps({"kind": "survey", "model": model, "topic": topic, "source": source, "calls": modules.js(said), "usage": [u, u2]}, indent=1, ensure_ascii=False) + "\n")
    return json.loads(f.read_text())


def number(f, want):
    """An answer such as 5 where CPython has 5.0: equal, but not the same."""
    def kinds(x): return tuple(map(kinds, x)) if isinstance(x, (list, tuple)) else tuple(kinds(p) for p in x.items()) if isinstance(x, dict) else type(x).__name__
    r = t.report(f, [t.call(q) for q in want["calls"]]).split("\n")[-len(want["calls"]):]
    bad = [f"{q} gives {l[:150]}, not {g[1][:150]}" for q, l, g in zip(want["calls"], r, want["answers"]) if g[0] == "ok" and kinds(t.plain(t.value(l))) != kinds(t.plain(c.ast.literal_eval(g[1])))]
    return f"{len(bad)} of another kind: {bad[0]}" if bad else ""


def look(d):
    """What differs from CPython, for the program as it stands, respelled and put together from its parts."""
    good = []
    for q in d["calls"]:
        try: t.call(q); good.append(q)
        except (SyntaxError, AttributeError): pass
    try: got = modules.run(d["source"], good)
    except Exception as e: return [("CPython itself", str(e)[:200])]
    want = {"calls": [], "answers": []}
    for q, g in zip(good, got):
        try: g[0] == "!" or c.ast.literal_eval(g); want["calls"].append(q); want["answers"].append(["fails", ""] if g[0] == "!" else ["ok", g])
        except (ValueError, SyntaxError): pass   # an object, which has no literal
    bad = []
    with tempfile.TemporaryDirectory() as w:
        for how, text in (("as it stands", d["source"]), ("respelled", c.respell(d["source"]))):
            f = Path(w, "p.b"); f.write_text(text); r = c.wrong("short", f, want) or number(f, want)
            if r: bad.append((how, r[:400])); continue
            names = [n for n in t.short_b.parts(f, ["no such name"])[1].partition("only")[2].split()]; new = "\n".join(t.short_b.parts(f, [n])[1].split("\n# u")[0] for n in names[:4])
            code, said, _ = t.short_b.parts(f, (), new); r = said if code else c.wrong("short", f, want)
            if r: bad.append((how + ", four parts put back", r[:400]))
    return bad


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("group"); p.add_argument("--dir", default="g-A"); p.add_argument("--jobs", type=int, default=6); a = p.parse_args()
    with cf.ThreadPoolExecutor(a.jobs) as ex: made = list(ex.map(lambda j: make(a, *j), enumerate(TOPICS[a.group]))); found = list(ex.map(look, made))
    for i, (d, bad) in enumerate(zip(made, found)):
        for how, r in bad: print(f"{i:02} {d['model']}, {d['topic']}, {how}: {r}")
    print(sum(not b for b in found), "of", len(found), "programs give CPython's answers,", sum(len(d["calls"]) for d in made), "calls")
