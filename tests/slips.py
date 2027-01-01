#!/usr/bin/env python3
"""Slips of the pen: the programs of tests/slips.txt, each changed at a few places, for both commands.

    python3 -B tests/slips.py FREE RUST [-n CHANGES] [-s SEED] [--show]

Three searches. In CHANGES programs a stray word is written at one place: a program that is accepted all the same, with the id that it had before, has
a word that means nothing, and nobody was told. In as many words are added, doubled, left out and swapped, and brackets closed twice. In half as many
one word stands in the place of another of its kind, such as one type for another: both commands must give the same reply to each, to the letter, and
write the same bytes. The same seed gives the same changes. A test harness, not part of the product.
"""
import argparse, collections, concurrent.futures as cf, hashlib, json, os, pathlib, random, re, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOKEN = re.compile(r'\s+|;[^\n]*|b?"(?:\\.|[^"\\])*"|[()\[\]{}]|[^\s()\[\]{};"]+|.', re.S)
WORD = re.compile(r"[%@$^.']?\w+")
STRAY = ("7", "zz", "(zz 1)")
ADDED = STRAY + ("()", "(", ")", "[", "]", "_", "true", "-1", '"q"', 'b"00"', "?", "I", "@f", "$0", "%0", "^0", "=", "->", ":", "|", "~", "!")


def programs():
    parts = re.split(r"^--- (\S+)\n", (ROOT / "tests/slips.txt").read_text(), flags=re.M)[1:]
    return {name: TOKEN.findall(text) for name, text in zip(parts[::2], parts[1::2])}


def plain(said):
    """A reply without what the two commands count differently, and without the ids of functions that are refused before they have one in BAIFAI."""
    if isinstance(said, dict): return {k: plain(v) for k, v in said.items() if k not in ("compile_steps", "contract_steps", "node_id")}
    return [plain(v) for v in said] if isinstance(said, list) else said


def harmless(tokens, i, word):
    """One more name that nobody uses: (zz 1) among those of a `let`, or zz for what an empty variant holds."""
    before = [t for t in tokens[:i] if not t.isspace()]
    if word == "zz": return tokens[i] == ")" and before[-3:-1] == ["(", "("]
    depth = 0
    for k in range(len(before) - 1, 0, -1):
        depth += (before[k] == ")") - (before[k] == "(")
        if depth < 0: return word[0] == "(" and before[k - 1] == "let"
    return False


def solid(tokens): return [i for i, t in enumerate(tokens) if not t.isspace() and not t.startswith(";")]


def kind(word): return word[0] if word[0] in "%@$^.'" else "0" if word.isdigit() else "A" if word[0].isupper() else "a"


def others(tokens):
    """Every program in which one word has become another of its kind from the same program: a type another type, a field another field.
    A register, a parameter or a place in a tuple becomes one that isn't there, too."""
    found = [(i, m.start(), m[0]) for i in solid(tokens) if '"' not in tokens[i] for m in WORD.finditer(tokens[i])]; like = collections.defaultdict(set)
    for _, _, word in found:
        like[kind(word)].add(word)
        if word[0] in "%$^." and word[1:].isdigit(): like[word[0]] |= {word[0] + str(n) for n in range(3)}
    for i, at, word in found:
        for other in sorted(like[kind(word)] - {word}): yield kind(word), "".join([*tokens[:i], tokens[i][:at], other, tokens[i][at + len(word):], *tokens[i + 1:]])


def slip(rnd, tokens, words):
    """One or two changes of the kinds that a hurried writer makes."""
    out, places = list(tokens), solid(tokens); closers = [i for i in places if tokens[i] == ")"]
    for _ in range(rnd.randint(1, 2)):
        i, j, kind = rnd.choice(places), rnd.choice(places), rnd.choice(("add", "double", "drop", "swap", "other", "close"))
        if kind == "add": out[i] = f" {rnd.choice(ADDED)} {out[i]}"
        elif kind == "double": out[i] = f"{out[i]} {out[i]}"
        elif kind == "drop": out[i] = " "
        elif kind == "close": i = rnd.choice(closers); out[i] += ")"
        elif kind == "other": out[i] = f" {rnd.choice(words)} "
        else: out[i], out[j] = f" {out[j]} ", f" {out[i]} "
    return "".join(out)


def twice(rust, free, source):
    """The last Rust command names no line where a name is defined twice, and may speak of the measure of one of the two instead."""
    for reply in (rust, free):
        if reply.get("exit") != 1 or reply.get("success") is not False or reply.get("status") != "invalid": return False
        if "made" not in reply or reply["made"] is not None or len(reply.get("diagnostics") or []) != 1: return False
    if {**free, "diagnostics": rust["diagnostics"]} != rust: return False
    a, b = rust["diagnostics"][0], free["diagnostics"][0]
    match = re.fullmatch(r"line ([1-9]\d*)(?:, col 1|: in this declaration): '([^']+)' is defined twice", b.get("message", ""))
    if not match or b != dict(code="E_DUPLICATE", severity="error", message=match[0]): return False
    name, lines = match[2], source.splitlines()
    decl = re.compile(r"!?(?:fn|test)\s+" + re.escape(name) + r"\b")
    places = [i for i, line in enumerate(lines, 1) if decl.match(line)]
    if len(places) < 2 or places[1] != int(match[1]): return False
    if a == dict(code="E_DUPLICATE", severity="error", alias=name, message=f"duplicate bind alias '{name}' in batch"): return True
    # Renaming a member of a mutually recursive pair may strand its partner's measure.
    m = re.fullmatch(r"line ([1-9]\d*), col [1-9]\d*: '([^']+)' doesn't call itself, so nothing compares its measure '~'", a.get("message", ""))
    if not m or a != dict(code="E_COMPACT_SYNTAX", severity="error", message=m[0]): return False
    row = int(m[1]) - 1
    if row >= len(lines) or not re.match(r"fn\s+" + re.escape(m[2]) + r"\b.*~", lines[row]): return False
    return m[2] == name or any(re.search("@" + re.escape(m[2]) + r"\b", lines[i - 1]) for i in places)


# The one sentence that names what 2.2.0 doesn't have: ours, and the old one.
LISTS = ("('type', 'sealed', 'message', 'packed', 'bitstruct', 'adt', 'fn', 'op', 'test', or 'alias')", "('type', 'packed', 'bitstruct', 'adt', 'fn', 'test', or 'alias')")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("free"); ap.add_argument("rust"); ap.add_argument("-n", type=int, default=2000)
    ap.add_argument("-s", type=int, default=1); ap.add_argument("--show", action="store_true"); ap.add_argument("--jobs", type=int, default=8); a = ap.parse_args()
    env = {**os.environ, "BAIFAI_COMPILER": os.environ.get("BAIFAI_COMPILER") or str(ROOT / "target/baifai/rebuilt.bf")}
    rnd, base = random.Random(a.s), programs(); words = sorted({t for tokens in base.values() for i in solid(tokens) for t in [tokens[i]] if t not in "()[]{}"})
    with tempfile.TemporaryDirectory() as folder, cf.ThreadPoolExecutor(a.jobs) as pool:
        def reply(command, name, text, full=()):
            """What the command says about the text, with the bytes that it wrote."""
            with tempfile.TemporaryDirectory(dir=folder) as here:
                pathlib.Path(here, name).write_text(text)
                try: done = subprocess.run([os.path.abspath(command), "assemble", name, "x.bf", "--json", "--no-cache", *full], cwd=here, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
                except subprocess.TimeoutExpired: return {"stopped": "after 120 seconds"}
                try: said = json.loads((done.stdout or done.stderr).replace(*LISTS))
                except ValueError: return {"no JSON": (done.stdout + done.stderr)[:300], "exit": done.returncode}
                made = pathlib.Path(here, "x.bf")
                return {"exit": done.returncode, "made": hashlib.sha256(made.read_bytes()).hexdigest() if made.exists() else None, **plain(said)}
        ids = {name: reply(a.rust, name, "".join(tokens)).get("program_id") for name, tokens in base.items()}
        if None in ids.values(): sys.exit(f"these programs must be right before anything is changed: {[n for n, i in ids.items() if i is None]}")

        places = [(name, i, word) for name, tokens in base.items() for i in solid(tokens) for word in STRAY if not harmless(tokens, i, word)]; rnd.shuffle(places)
        def stray(place):
            name, i, word = place; tokens = base[name]
            return name, i, word, reply(a.rust, name, "".join(tokens[:i] + [f" {word} "] + tokens[i:])).get("program_id") == ids[name]
        ignored = [r[:3] for r in pool.map(stray, places[:a.n]) if r[3]]
        print(f"{min(a.n, len(places))} of {len(places)} places with a stray word, {len(ignored)} ignored")
        for name, i, word in ignored[:20]: tokens = base[name]; print(f"  {name}:", re.sub(r"\s+", " ", "".join(tokens[max(0, i - 12):i])), f"<<{word}>>", re.sub(r"\s+", " ", "".join(tokens[i:i + 9])))

        def both(job): return job, reply(a.rust, *job), reply(a.free, *job, ("--full",))  # which leaves nothing out of a long reply
        def compare(what, jobs):
            """Whether the two commands say and write the same for each of these programs."""
            ways, verdicts, duplicates = collections.defaultdict(list), collections.Counter(), 0
            for job, rust, free in pool.map(both, jobs):
                verdicts["accepted" if rust.get("success") else "refused"] += 1
                if rust == free: continue
                if twice(rust, free, job[1]):
                    duplicates += 1
                    continue
                ways[re.sub(r"'[^']*'|\d+", "_", str([(k, rust.get(k), free.get(k)) for k in sorted(rust.keys() | free.keys()) if rust.get(k) != free.get(k)][:1]))].append((job, rust, free))
            print(f"{len(jobs)} {what}, {dict(verdicts)}, {duplicates} known duplicate-name differences, {sum(map(len, ways.values()))} with two different replies, in {len(ways)} ways", flush=True)
            for found in sorted(ways.values(), key=len, reverse=True)[:None if a.show else 10]:
                (name, text), rust, free = min(found, key=lambda f: len(f[0][1])); keys = [k for k in sorted(rust.keys() | free.keys()) if rust.get(k) != free.get(k)]
                said = [json.dumps({k: reply.get(k) for k in keys}) for reply in (rust, free)]; at = max(0, len(os.path.commonprefix(said)) - 150)
                print(f"  {len(found)} like this one, from {name}:"); [print(f"    {who} {words[at:at + 450]}") for who, words in zip(("Rust  ", "BAIFAI"), said)]
                if a.show: print("    " + text.replace("\n", "\n    "))
            return not ways
        names = sorted(base); whole = [(name, "".join(base[name])) for name in names]
        right = compare("programs with slips of the pen", whole + [(name, slip(rnd, base[name], words)) for name in rnd.choices(names, k=a.n)])
        # Types, fields and names all take a turn. Of the words in small letters, most of them the language's own, and of the numbers a part does.
        near = [(k in "a0", rnd.random(), name, text) for name in names for k, text in others(base[name])]
        right &= compare(f"of {len(near)} programs with one word in the place of another", [job[2:] for job in sorted(near)[:a.n // 2]])
    sys.exit(bool(ignored) or not right)


if __name__ == "__main__": main()
