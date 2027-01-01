"""Types with a range in the guest front end: `type Place = I 0..1000`.

Run python3 -B tests/guarantee_ranges.py target/cli/baifai target/baifai/rebuilt.bf.
A range stands for contracts, and nothing else: each program is compared with one that has them written out, and both have to be the same program.
Each false twin is refused for its range alone: with `I` in its place it builds. What is not checked: a value inside a function, which has no range
before it is given to a function or returned, and a value from outside the program, as an argument of `run --call`.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantees import digest, require

P = "type Place = I 0..1000\n"
NEXT = "fn next(Place)->I:(+ $0 1)\n"


def within(what, low=0, high=1000):
    return f"(& (>= {what} {low}) (<= {what} {high}))"


# a program with a range, and the same with contracts
TAKEN = {
    "parameter": (P + NEXT, f"fn next(I)->I ? {within('$0')}:(+ $0 1)"),
    "result": (P + "fn half(Place)->Place:(/ $0 2)", f"fn half(I)->I ? {within('$0')} ! {within('$ret')}:(/ $0 2)"),
    "two": (P + "fn mid(Place I Place)->I:(+ (/ (+ $0 $2) 2) (% $1 7))",
            f"fn mid(I I I)->I ? (& {within('$0')} {within('$2')}):(+ (/ (+ $0 $2) 2) (% $1 7))"),
    "tuple": (P + "fn size((* Place S Place))->I:(- (.2 $0) (.0 $0))",
              f"fn size((* I S I))->I ? (& {within('(.0 $0)')} {within('(.2 $0)')}):(- (.2 $0) (.0 $0))"),
    "option": (P + "fn of(O<Place>)->I:(match $0 ((none) 0) ((some p) (+ p 1)))",
               f"fn of(O<I>)->I ? (match $0 ((_) true) ((v) {within('v')})):(match $0 ((none) 0) ((some p) (+ p 1)))"),
    "option_result": (P + f"fn to(I)->O<Place>:(if {within('$0')} (some $0) none)",
                      f"fn to(I)->O<I> ! (match $ret ((_) true) ((v) {within('v')})):(if {within('$0')} (some $0) none)"),
    "variant": (P + "adt At = Here(Place I) | Gone | Name(S)\nfn of(At)->I:(match $0 ((Here p _) (+ p 1)) ((Gone) 0) ((Name _) 1))",
                "adt At = Here(I I) | Gone | Name(S)\nfn of(At)->I ? (match $0 ((Here v) " + within("(.0 v)") +
                ") ((Gone) true) ((Name _) true)):(match $0 ((Here p _) (+ p 1)) ((Gone) 0) ((Name _) 1))"),
    "named_type": (P + "type Span = (* Place Place)\nfn size(Span)->I:(- (.1 $0) (.0 $0))",
                   f"fn size((* I I))->I ? (& {within('(.0 $0)')} {within('(.1 $0)')}):(- (.1 $0) (.0 $0))"),
    "declared_later": ("fn next(Place)->I:(+ $0 1)\ntype Place = I 0..1000", f"fn next(I)->I ? {within('$0')}:(+ $0 1)"),
    "negative": ("type Turn = I -180..179\nfn left(Turn)->I:(- $0 1)", f"fn left(I)->I ? {within('$0', -180, 179)}:(- $0 1)"),
    "own_contract": (P + "fn part(Place Place)->I ? (> $1 0) ! (<= $ret $0):(/ $0 $1)",
                     f"fn part(I I)->I ? (if (& {within('$0')} {within('$1')}) (> $1 0) false) ! (<= $ret $0):(/ $0 $1)"),
    "own_promise": (P + "fn part(Place)->Place ! (<= $ret $0):(/ $0 3)",
                    f"fn part(I)->I ? {within('$0')} ! (if {within('$ret')} (<= $ret $0) false):(/ $0 3)"),
    "recursion": (P + "fn down(Place)->I ~ $0:(if (<= $0 0) 0 (@down (- $0 1)))", f"fn down(I)->I ? {within('$0')} ~ $0:(if (<= $0 0) 0 (@down (- $0 1)))"),
    "generic": (P + "fn at[T]([T] Place)->O<T>:(list_get $0 (+ $1 1))\nfn a([S])->O<S>:(@at $0 3)",
                f"fn at[T]([T] I)->O<T> ? {within('$1')}:(list_get $0 (+ $1 1))\nfn a([S])->O<S>:(@at $0 3)"),
    "same_name_as_a_parameter": (P + "fn same[Place](Place)->Place:$0\nfn a(I)->I:(@same $0)", "fn same[T](T)->T:$0\nfn a(I)->I:(@same $0)"),
    "sealed": ("sealed Id = I 0..1000 by id\nfn id(I)->Id:(clamp $0 0 1000)\nfn next(Id)->I:(+ $0 1)",
               f"sealed Id = I by id\nfn id(I)->Id ! {within('$ret')}:(clamp $0 0 1000)\nfn next(Id)->I ? {within('$0')}:(+ $0 1)"),
    "made": (P + NEXT + "fn read(I)->O<I>:(match (@Place.of $0) ((none) none) ((some p) (some (@next p))))",
             f"fn next(I)->I ? {within('$0')}:(+ $0 1)\nfn read(I)->O<I>:(match (@Place.of $0) ((none) none) ((some p) (some (@next p))))\n"
             f"fn Place.of(I)->O<I> ! (match $ret ((_) true) ((v) {within('v')})):(if {within('$0')} (some $0) none)"),
    "no_use_of_it": (P + "fn next(I)->I:(sadd $0 1)", "fn next(I)->I:(sadd $0 1)"),
}
# refused, each by the code behind it; with `I` instead of the range it builds
REFUSED = {
    "too_big": (P + "fn bad(Place)->Place:(sadd $0 1)", "E_COUNTEREXAMPLE"),
    "too_small": (P + "fn bad(Place)->Place:(ssub $0 1)", "E_COUNTEREXAMPLE"),
    "from_outside": (P + "fn next(Place)->I:(sadd $0 1)\nfn bad(I)->I:(@next $0)", "E_COUNTEREXAMPLE"),
    "one_too_many": (P + "fn next(Place)->I:(sadd $0 1)\nfn bad(I)->I:(if (& (>= $0 0) (<= $0 1001)) (@next $0) 0)", "E_COUNTEREXAMPLE"),
    "tuple": (P + "fn bad(I)->(* I Place):(tup 1 $0)", "E_COUNTEREXAMPLE"),
    "option": (P + "fn bad(I)->O<Place>:(some $0)", "E_COUNTEREXAMPLE"),
    "variant": (P + "adt At = Here(Place) | Gone\nfn bad(I)->At:(Here $0)", "E_COUNTEREXAMPLE"),
    "variant_given": (P + "adt At = Here(Place) | Gone\nfn of(At)->I:(match $0 ((Here p) (sadd p 1)) ((Gone) 0))\nfn bad(I)->I:(@of (Here $0))", "E_COUNTEREXAMPLE"),
    "own_contract_says_less": (P + "fn next(Place)->I ? true:(sadd $0 1)\nfn bad(I)->I:(@next $0)", "E_COUNTEREXAMPLE"),
    "recursion": (P + "fn bad(Place I)->I ~ (if (> $1 0) $1 0):(if (<= $1 0) $0 (@bad (sadd $0 1) (- $1 1)))", "E_COUNTEREXAMPLE"),
    "step": (P + "fn add(I Place)->I:(sadd $0 $1)\nfn bad([I])->I:(fold $0 0 @add)", "E_"),
    "generic": (P + "fn at[T]([T] Place)->O<T>:(list_get $0 $1)\nfn bad([S] I)->O<S>:(@at $0 $1)", "E_COUNTEREXAMPLE"),
    "another_range": (P + "type Small = I 0..10\nfn of(Small)->I:(sadd $0 1)\nfn bad(Place)->I:(@of $0)", "E_COUNTEREXAMPLE"),
    "list": (P + "fn bad([Place])->I:(list_len $0)", "E_RANGE"),
    "map": (P + "fn bad({S Place})->I:(map_len $0)", "E_RANGE"),
    "list_result": (P + "fn bad(I)->[Place]:(list I $0)", "E_RANGE"),
    "list_in_an_option": (P + "fn bad((O [Place]))->I:1", "E_RANGE"),
    "list_in_a_body": (P + "fn bad(I)->I:(list_len (list Place $0))", "E_RANGE"),
    "map_in_a_body": (P + "fn bad()->I:(map_len (map_new S Place))", "E_RANGE"),
    "list_in_blocks": (P + "fn bad(I)->I = (cfg (b0 () (%0 list_of Place $0) (%1 list_len %0) (ret %1)))", "E_RANGE"),
    "type_named_like_a_parameter": ("type T = I 0..1000\ntype Q = (* T I)\nfn of[T](T Q)->I:(sadd (.0 $1) 1)\nfn bad(I)->I:(@of \"x\" (tup $0 1))", "E_COUNTEREXAMPLE"),
    "tree": (P + "adt T = Leaf | Node(T Place T)\nfn bad(T)->I:1", "E_RANGE"),
    "generic_list": (P + "fn of[T]([(* T Place)])->I:(list_len $0)\nfn bad([(* S I)])->I:(@of $0)", "E_RANGE"),
}
# no range at all
WRONG = {
    "turned": "type Place = I 10..1\nfn f(Place)->I:$0",
    "text": "type Place = S 0..10\nfn f(Place)->S:$0",
    "no_number": "type Place = I 0..n\nfn f(Place)->I:$0",
    "too_long": "type Place = I 0..9223372036854775808\nfn f(Place)->I:$0",
    "one_dot": "type Place = I 0.10\nfn f(Place)->I:$0",
}


def ranges(cli, guest, tmp):
    hashes = digest(cli), digest(guest)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("BAIFAI_")}, "BAIFAI_COMPILER": str(guest), "BAIFAI_MAX_MEMORY": "2048"}

    def command(*args):
        done = subprocess.run([str(cli), *map(str, args)], cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
        return done.returncode, done.stdout, done.stderr

    def build(name, source):
        file = tmp / name
        file.write_text(("!bf2p " if name.endswith("p") else "!bf2 ") + "ranges\n" + source + "\n")
        image = file.with_suffix(".bf")
        code, out, err = command("build-total", file.name, image.name, "--json")
        reply = json.loads(out or err)
        require(reply["success"] == image.exists() == (code == 0), (name, reply))
        return reply

    def taken(name):
        ranged, written = TAKEN[name]
        a, b = build(name + ".bfc", ranged), build(name + "_written.bfc", written)
        require(a["success"] and a["total_proven"] and b["success"], (name, a, b))
        require(a["program_id"] == b["program_id"], (name, "another program than with the contracts written out"))
        return dict(name=name, strict="proven", program_id=a["program_id"])

    def refused(name):
        source, code = REFUSED[name]
        reply = build("no_" + name + ".bfc", source)
        require(not reply["success"] and reply["diagnostics"][0]["code"].startswith(code), (name, reply))
        plain = build("open_" + name + ".bfc", re.sub(r" -?\d+\.\.\d+", "", source))
        require(plain["success"], (name, "wrong in another way too", plain))
        return dict(name=name, strict=reply["diagnostics"][0]["code"], message=reply["diagnostics"][0]["message"])

    def wrong(name):
        reply = build("wrong_" + name + ".bfc", WRONG[name])
        require(not reply["success"] and reply["diagnostics"][0]["code"] == "E_COMPACT_SYNTAX", (name, reply))
        return dict(name=name, strict="E_COMPACT_SYNTAX", message=reply["diagnostics"][0]["message"])

    def others():
        # the contracts go with the function into the modules that import it, and into the other notation
        require(build("places.bfc", P + NEXT + "fn low()->Place:7")["success"], "no module")
        require(build("use.bfc", '!use "places.bf" *\nfn go()->I:(@next (@low))')["success"], "the promise of an import isn't known")
        reply = build("bad_use.bfc", '!use "places.bf" *\nfn go(I)->I:(@next $0)')
        require(not reply["success"] and reply["diagnostics"][0]["code"] == "E_COUNTEREXAMPLE", reply)
        prefix = "!type Place = I 0..1000\n\n!fn next(Place)->I\n  ret (+ $0 1)\n"
        require(build("prefix.bfp", prefix)["success"] and build("same.bfc", P + NEXT)["success"], "no second notation")
        ids = [json.loads(command("inspect", name, "--json")[1])["aliases"]["next"] for name in ("prefix.bf", "same.bf")]
        require(ids[0] == ids[1], "another function in the prefix notation")
        # its range alone isn't a use of a parameter
        reply = build("unread.bfc", P + "fn fee(Place Place (* Place I))->I:(+ $0 1)\nfn all(Place I)->I ? (> $0 3):1")
        require(reply["success"] and sorted(reply["unread"]) == ["all.$1", "fee.$1", "fee.$2"], reply)
        return [dict(name="others", strict="proven")]

    with ThreadPoolExecutor(6) as pool:
        last = pool.submit(others)
        rows = list(pool.map(taken, TAKEN)) + list(pool.map(refused, REFUSED)) + list(pool.map(wrong, WRONG)) + last.result()
    require(len(rows) == len(TAKEN) + len(REFUSED) + len(WRONG) + 1 and hashes == (digest(cli), digest(guest)), "missing case, or the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], results=rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(ranges(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
