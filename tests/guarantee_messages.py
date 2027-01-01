"""Messages in the guest front end: `message Grant (who S 1..64) (until O<I>)`, `(decode Grant x)` and `(encode Grant v)`.

Run python3 -B tests/guarantee_messages.py target/cli/baifai target/baifai/rebuilt.bf [SEED [MODULES]].
Random declarations read random texts, half of them damaged, and have to take exactly those that a reader in Python takes, which knows nothing of this
one. What is read is written again and compared with the text that Python writes. Every module has to pass the strict gate. Each kind of fault that a reader by
hand has let through has a case with its error text. Not checked: that a text which another program writes means what its author thinks.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

from guarantees import digest, require

LOW, HIGH = -2**63, 2**63 - 1
LETTERS = ["a", "b", "Z", "0", " ", "\"", "\\", "/", "\n", "\t", "\r", "\x01", "\x1f", "\x7f", "é", "€", "😀", "\u2028", "{", "]", ",", ":"]
WORDS = ["low", "high", "mid range", "é", "a\"b"]
KEYS = ["who", "path", "n", "op", "type", "content-type", "x y", "é", "fn", "a\\b", "default", "test"]


class Bad(Exception):
    pass


# --- types: ("S", lo, hi) ("I", lo, hi) ("B",) ("W", words) ("O", type) ("L", type, lo, hi) ("M", type) ("R", name)

def some_type(rng, names, depth):
    kind = rng.choice("SIBWSI" + ("OLMRLR" if depth else ""))
    if kind == "S":
        return ("S", *(sorted(rng.sample(range(7), 2)) if rng.random() < .5 else (0, None)))
    if kind == "I":
        return ("I", *(sorted(rng.sample([LOW, -300, -1, 0, 9, 1000, HIGH], 2)) if rng.random() < .5 else (LOW, HIGH)))
    if kind == "W":
        return ("W", rng.sample(WORDS, rng.randint(1, 3)))
    if kind == "O":
        inner = some_type(rng, names, depth - 1)
        return inner if inner[0] == "O" else ("O", inner)
    if kind == "L":
        return ("L", free(some_type(rng, names, depth - 1)), *(sorted(rng.sample(range(4), 2)) if rng.random() < .4 else (0, None)))
    if kind == "M":
        return ("M", free(some_type(rng, names, depth - 1)))
    return ("R", rng.choice(names)) if kind == "R" and names else ("B",)


# limits stand behind a field, so nothing inside a list has any
def free(t):
    return {"S": ("S", 0, None), "I": ("I", LOW, HIGH), "O": ("O", free(t[1])) if t[0] == "O" else t, "L": ("L", *t[1:2], 0, None)}.get(t[0], t)


def text_of(t):
    if t[0] in "SIB":
        return t[0]
    if t[0] == "W":
        return "(" + " ".join(json.dumps(w, ensure_ascii=False) for w in t[1]) + ")"
    return {"O": lambda: f"(O {text_of(t[1])})", "L": lambda: f"[{text_of(t[1])}]", "M": lambda: f"{{S {text_of(t[1])}}}", "R": lambda: t[1]}[t[0]]()


def limits_of(t):
    if t[0] == "O":
        return limits_of(t[1]) if t[1][0] in "SI" else ""
    if t[0] in "SIL" and t[-1] is not None and t[-2:] != (LOW, HIGH):
        return f" {t[-2]}..{t[-1]}"
    return ""


def some_message(rng, names, depth):
    def fields(taken):
        out = []
        for key in rng.sample([k for k in KEYS if k != taken], rng.randint(0 if taken else 1, 4)):
            t = some_type(rng, names, depth)
            out.append((key, t, some_value(rng, t, {}) if t[0] in "SIBW" and rng.random() < .3 else None))
        return out
    if rng.random() < .35:
        words = rng.sample(WORDS + ["Two", "keys"], rng.randint(2, 4))
        tag = rng.choice(["op", "type", "x y"])
        return (tag, [(f"V{i}", w, fields(tag)) for i, w in enumerate(words)])
    return ("", [("", "", fields(""))])


def name_text(key):
    return key if key.replace("-", "").isascii() and key.replace("-", "").isalpha() else json.dumps(key, ensure_ascii=False)


def declared(name, message):
    def fields(fs):
        return " ".join(f"({name_text(k)} {text_of(t)}{limits_of(t)}{'' if d is None else ' = ' + literal(d, source_text)})" for k, t, d in fs)
    tag, kinds = message
    return f"message {name} " + (fields(kinds[0][2]) if not tag else f"by {name_text(tag)} " + " ".join(f"({v} {json.dumps(w, ensure_ascii=False)} {fields(fs)})" for v, w, fs in kinds))


def literal(v, text=None):
    return ("true" if v else "false") if isinstance(v, bool) else str(v) if isinstance(v, int) else (text or quote)(v)


# a text in the source: other control characters stand there as they are
def source_text(s):
    return '"' + "".join({"\"": "\\\"", "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c, c) for c in s) + '"'


# --- values: texts, numbers, True, None, lists, ("map", {..}), ("record", kind, [..])

def some_value(rng, t, messages):
    if t[0] == "S":
        size = rng.randint(t[1], 6 if t[2] is None else t[2])
        out = ""
        while len(out.encode()) < size:
            out += rng.choice([c for c in LETTERS if len((out + c).encode()) <= size])
        return out
    if t[0] == "I":
        return rng.choice([t[1], t[2], rng.randint(t[1], t[2]), min(max(rng.randint(-20, 20), t[1]), t[2])])
    if t[0] == "B":
        return rng.random() < .5
    if t[0] == "W":
        return rng.choice(t[1])
    if t[0] == "O":
        return None if rng.random() < .4 else some_value(rng, t[1], messages)
    if t[0] == "L":
        return [some_value(rng, t[1], messages) for _ in range(rng.randint(t[2], 3 if t[3] is None else t[3]))]
    if t[0] == "M":
        return ("map", {k: some_value(rng, t[1], messages) for k in rng.sample(KEYS, rng.randint(0, 2))})
    kind = rng.choice(messages[t[1]][1])
    return ("record", kind, [some_value(rng, ft, messages) for _, ft, _ in kind[2]])


def quote(s):
    def one(c):
        return {"\"": "\\\"", "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t"}.get(c) or (f"\\u{ord(c):04x}" if c < " " else c)
    return '"' + "".join(map(one, s)) + '"'


# the text that `encode` has to write
def written(t, v, messages):
    if t[0] in "SIBW":
        return literal(v)
    if t[0] == "O":
        return "null" if v is None else written(t[1], v, messages)
    if t[0] == "L":
        return "[" + ",".join(written(t[1], x, messages) for x in v) + "]"
    if t[0] == "M":
        return "{" + ",".join(quote(k) + ":" + written(t[1], x, messages) for k, x in sorted(v[1].items())) + "}"
    tag, (_, word, fields), parts = messages[t[1]][0], v[1], v[2]
    members = [quote(tag) + ":" + quote(word)] if tag else []
    members += [quote(k) + ":" + written(ft, x, messages) for (k, ft, _), x in zip(fields, parts) if not (ft[0] == "O" and x is None)]
    return "{" + ",".join(members) + "}"


# another text with the same meaning
def loose(rng, t, v, messages):
    def gap():
        return rng.choice(["", "", "", " ", "\n\t", "\r\n "])

    def text(s):
        out = ""
        for c in s:
            units = c.encode("utf-16-be")
            out += "".join(f"\\u{units[i]:02x}{units[i + 1]:02X}" for i in range(0, len(units), 2)) if rng.random() < .2 or c < " " else "\\/" if c == "/" else quote(c)[1:-1]
        return '"' + out + '"'

    def members(pairs):
        rng.shuffle(pairs)
        return "{" + gap() + ",".join(f"{gap()}{text(k)}{gap()}:{gap()}{x}{gap()}" for k, x in pairs) + "}"
    if t[0] in "SW":
        return text(v)
    if t[0] in "IB":
        return literal(v)
    if t[0] == "O":
        return "null" if v is None else loose(rng, t[1], v, messages)
    if t[0] == "L":
        return "[" + gap() + ",".join(gap() + loose(rng, t[1], x, messages) + gap() for x in v) + "]"
    if t[0] == "M":
        return members([(k, loose(rng, t[1], x, messages)) for k, x in v[1].items()])
    tag, (_, word, fields), parts = messages[t[1]][0], v[1], v[2]
    pairs = [(tag, text(word))] if tag else []
    for (k, ft, d), x in zip(fields, parts):
        if not ((x is None and ft[0] == "O" or d is not None and x == d and type(x) is type(d)) and rng.random() < .6):
            pairs.append((k, loose(rng, ft, x, messages)))
    return members(pairs)


# --- what a text means, by Python's own reader

class Pairs(list):
    pass


def taken(raw, name, messages):
    def no(_):
        raise Bad
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=Pairs, parse_float=no, parse_constant=no)
        return meaning(("R", name), value, messages)
    except (ValueError, Bad, RecursionError):
        return None


def meaning(t, v, messages):
    def need(ok):
        if not ok:
            raise Bad
    if t[0] in "SW":
        need(isinstance(v, str))
        size = len(v.encode("utf-8"))  # half of a pair has no bytes
        need(v in t[1] if t[0] == "W" else t[1] <= size and (t[2] is None or size <= t[2]))
        return v
    if t[0] == "I":
        need(type(v) is int and t[1] <= v <= t[2])
        return v
    if t[0] == "B":
        need(type(v) is bool)
        return v
    if t[0] == "O":
        return None if v is None else meaning(t[1], v, messages)
    if t[0] == "L":
        need(isinstance(v, list) and not isinstance(v, Pairs) and t[2] <= len(v) and (t[3] is None or len(v) <= t[3]))
        return [meaning(t[1], x, messages) for x in v]
    need(isinstance(v, Pairs))
    keys = [k for k, _ in v]
    need(len(set(keys)) == len(keys))
    for k in keys:
        k.encode("utf-8")
    if t[0] == "M":
        return ("map", {k: meaning(t[1], x, messages) for k, x in v})
    tag, kinds = messages[t[1]]
    members = dict(v)
    if tag:
        need(isinstance(members.get(tag), str))
        word = members.pop(tag)
        kinds = [k for k in kinds if k[1] == word]
        need(kinds)
    kind, parts = kinds[0], []
    for k, ft, d in kind[2]:
        need(k in members or d is not None or ft[0] == "O")
        parts.append(meaning(ft, members.pop(k), messages) if k in members else d)
    need(not members)
    return ("record", kind, parts)


def damaged(rng, raw):
    cut = rng.randrange(len(raw) + 1)
    junk = rng.choice([b",", b"}", b"]", b"\"", b"{", b"[", b":", b"0", b"-", b".5", b"e3", b"null", b"7", b"\\", b"\x00", b"\xff", b"\xc3", b" ", b"true", b"\\ud83d", b"\"x\":1,", b"1"])
    return rng.choice([raw[:cut] + junk + raw[cut:], raw[:cut] + raw[cut + 1:], raw[:cut] + junk + raw[cut + 1:], raw[:cut], raw + junk, raw[:cut] + raw[cut:] + raw[cut:],
                       raw.replace(b",", junk, 1), raw.replace(b":", b":" + junk, 1), raw.replace(b"\"", b"", 1)])


# --- faults that readers by hand have had, and what is said now

GRANT = "message Grant (who S 1..16) (path S) (until O<I>)\n"
ACT = ("message Act by op (Mint \"mint\" (who S 1..8) (rights I 0..7)) (Keys \"keys\") (Edit \"edit\" (path S) (keep B = false) (order (\"old\" \"new\") = \"new\"))\n")
REPLAYED = {
    "unknown_member_gave_all_rights": (GRANT, "Grant", '{"who":"ann","path":"/a","path_prefix":"/a/b"}', "path_prefix: unknown"),
    "wrong_kind_was_ignored": (ACT, "Act", '{"op":"edit","path":"/a","keep":"yes"}', "keep: expected true or false"),
    "wrong_word_was_ignored": (ACT, "Act", '{"op":"edit","path":"/a","order":"newest"}', 'order: expected one of "old", "new"'),
    "member_of_another_kind": (ACT, "Act", '{"op":"keys","who":"ann"}', "who: unknown"),
    "wrong_kind_in_another_kind": (ACT, "Act", '{"op":"keys","rights":"all"}', "rights: unknown"),
    "limit_is_named": (ACT, "Act", '{"op":"mint","who":"ann","rights":8}', "rights: expected a whole number from 0 to 7"),
    "size_is_named": (ACT, "Act", '{"op":"mint","who":"annabella","rights":7}', "who: expected a text of 1 to 8 bytes"),
    "missing_is_named": (GRANT, "Grant", '{"who":"ann"}', "path: missing"),
    "twice": (GRANT, "Grant", '{"who":"ann","path":"/a","wh\\u006f":"bob"}', "who: given twice"),
    "no_kind": (ACT, "Act", '{"who":"ann"}', "op: missing"),
    "unknown_kind": (ACT, "Act", '{"op":"mnit"}', 'op: expected one of "mint", "keys", "edit"'),
    "null_is_no_number": (ACT, "Act", '{"op":"mint","who":"ann","rights":null}', "rights: expected a whole number from 0 to 7"),
    "no_object": (GRANT, "Grant", '["ann"]', "expected an object"),
    "more_behind_it": (GRANT, "Grant", '{"who":"ann","path":"/a"} {}', "expected one value, and there is more behind it"),
    "place_in_a_list": ("message Item (n I)\nmessage All (items [Item])\n", "All", '{"items":[{"n":1},{"n":1.5}]}', "items.1.n: expected a whole number"),
    "place_in_a_map": ("message All (env {S [I]})\n", "All", '{"env":{"a":[1,2,"3"]}}', "env.a.2: expected a whole number"),
    "control_characters_are_kept": ("message T (t S)\n", "T", '{"t":"a\\u0007b\\u001f"}', '{"t":"a\\u0007b\\u001f"}'),
}
# declarations that are refused
REFUSED = {
    "no_field": ("message A\nfn f(I)->I:$0", "E_COMPACT_SYNTAX"),
    "no_type": ("message A (who)", "E_MESSAGE"),
    "twice": ("message A (who S) (who I)", "E_MESSAGE"),
    "declared_twice": ("message A (who S)\nmessage A (n I)", "E_MESSAGE"),
    "no_such_type": ("message A (who T)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
    "bytes": ("message A (who Y)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
    "limits_for_a_truth": ("message A (who B 0..1)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
    "itself": ("message A (who O<A>)", "E_MESSAGE"),
    "itself_by_another": ("message A (who [C])\nmessage C by op (X (a A)) (Y)", "E_MESSAGE"),
    "kind_twice": ("message A by op (X) (X (n I))", "E_MESSAGE"),
    "word_twice": ("message A by op (X \"a\") (Z \"a\")", "E_MESSAGE"),
    "one_kind": ("message A by op (X)", "E_MESSAGE"),
    "kind_has_the_member": ("message A by op (X (op I)) (Z)", "E_MESSAGE"),
    "no_message": ("type A = (* S)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
    "number_read": ("message A (who S)\nfn f(I)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
    "default_of_another_type": ("message A (who S = 4)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_TYPE"),
    "range_in_a_list": ("type P = I 0..9\nmessage A (who [P])\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_RANGE"),
    "seal": ("sealed K = S by k\nfn k(S)->K:$0\nmessage A (who K)\nfn f(S)->B:(match (decode A $0) ((_) false) ((_) true))", "E_MESSAGE"),
}


def messages(cli, guest, tmp, seed, modules):
    hashes = digest(cli), digest(guest)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("BAIFAI_")}, "BAIFAI_COMPILER": str(guest), "BAIFAI_MAX_MEMORY": "2048"}

    def command(*args):
        done = subprocess.run([str(cli), *map(str, args), "--json"], cwd=tmp, env=env, capture_output=True, text=True, timeout=600)
        return json.loads(done.stdout or done.stderr)

    def proven(name, source):
        (tmp / name).write_text(source)
        image = (tmp / name).with_suffix(".bf")
        reply = command("build-total", name, image.name)
        require(reply["success"] and reply["total_proven"], (name, source.split("\nfn ")[0], reply.get("diagnostics", [reply])[:3]))
        tests = command("run", image.name, "--max-steps", 10000000)["tests"]
        failed = [t["name"] for t in tests if t["status"] != "passed"]
        require(tests and not failed, (name, failed, [line for line in source.split("\n") if failed and line.startswith(f"test {failed[0]}:")], source.split("\nfn ")[0]))
        return reply

    def back(name):
        return f"fn back_{name}(Y)->S:(match (decode {name} $0) ((e) (str_concat \"no: \" e)) ((v) (encode {name} v)))\n"

    def random_module(i):
        rng = random.Random(seed * 1000 + i)
        known, source = {}, ""
        for k in range(rng.randint(1, 3)):
            name = f"M{k}"
            known[name] = some_message(rng, list(known), rng.randint(0, 2))
            source += declared(name, known[name]) + "\n"
        top, tests, seen = f"M{len(known) - 1}", [], [0, 0]
        for k in range(50):
            value = some_value(rng, ("R", top), known)
            raw = loose(rng, ("R", top), value, known).encode()
            whole = taken(raw, top, known)
            require(whole == value, ("the two readers in this file differ", raw, whole, value))
            if k % 2:
                raw = damaged(rng, raw)
            value = taken(raw, top, known)
            seen[value is None] += 1
            want = f"(== (@back_{top} b\"{raw.hex()}\") {source_text(written(('R', top), value, known))})" if value is not None else f"(== (str_slice (@back_{top} b\"{raw.hex()}\") 0 4) (some O<S> \"no: \"))"
            tests.append(f"test t{k}:(assert {want})")
        proven(f"r{i}.bfc", f"!bf2 r{i}\n{source}{back(top)}" + "\n".join(tests) + "\n")
        return seen

    def replayed(name):
        source, top, text, said = REPLAYED[name]
        want = said if said.startswith("{") else "no: " + said
        proven(f"f_{name}.bfc", f"!bf2 f\n{source}{back(top)}test t:(assert (== (@back_{top} b\"{text.encode().hex()}\") {source_text(want)}))\n")
        return dict(name=name, said=said)

    def refused(name):
        source, code = REFUSED[name]
        (tmp / f"no_{name}.bfc").write_text("!bf2 no\n" + source + "\n")
        reply = command("build-total", f"no_{name}.bfc", f"no_{name}.bf")
        require(not reply["success"] and reply["diagnostics"][0]["code"] == code, (name, reply))
        return dict(name=name, strict=reply["diagnostics"][0]["code"], message=reply["diagnostics"][0]["message"])

    def others():
        # each of two modules reads the same message, and one uses the other
        read = "fn who(S)->S:(match (decode Grant $0) ((e) e) ((g) (.0 g)))\n"
        proven("first.bfc", "!bf2 first\n" + GRANT + read + "test t:(assert (== (@who \"{}\") \"who: missing\"))\n")
        reply = proven("second.bfc", "!bf2 second\n!use \"first.bf\" *\n" + GRANT + "fn until(S)->I:(match (decode Grant $0) ((_) -1) ((g) (match (.2 g) ((_) 0) ((n) n))))\n"
                       "test t:(assert (& (== (@until \"{\\\"who\\\":\\\"a\\\",\\\"path\\\":\\\"\\\",\\\"until\\\":5}\") 5) (== (@who \"{\\\"who\\\":\\\"a\\\",\\\"path\\\":\\\"\\\"}\") \"a\")))\n")
        require(not reply.get("unread") and not reply.get("replaced"), reply)
        # in the prefix notation, with limits that the prover can use
        proven("third.bfp", "!bf2p third\n\n!type Place = I 0..1000\n\n!message At (n Place) (name S)\n\n!fn next(Place)->I\n  ret (+ $0 1)\n\n"
               "!fn read(S)->R<S,I>\n  %a = (decode At $0)?\n  ret (ok (@next (.0 %a)))\n\n!test t\n  req == (match (@read \"{\\\"n\\\":7,\\\"name\\\":\\\"\\\"}\") ((_) -1) ((n) n)) 8\n")
        return [dict(name="others", strict="proven")]

    with ThreadPoolExecutor(5) as pool:
        last = pool.submit(others)
        rows = list(pool.map(replayed, REPLAYED)) + list(pool.map(refused, REFUSED)) + last.result()
        seen = list(pool.map(random_module, range(modules)))
    require(hashes == (digest(cli), digest(guest)), "the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], seed=seed, modules=modules, taken=sum(a for a, _ in seen), refused=sum(b for _, b in seen), results=rows)


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4, 5):
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(messages(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp), *(list(map(int, sys.argv[3:])) + [20270101, 12][len(sys.argv) - 3:]))))
