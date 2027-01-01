"""Sealed types in the guest front end: programs that it takes, and false twins that pass off a value no maker made.

Run python3 -B tests/guarantee_seals.py target/cli/baifai target/baifai/rebuilt.bf.
What is checked: the source of a module, and the sources that import it. What is not: a value from outside the program, as an argument of `run --call`,
and a module that somebody builds by other means than this command and gives the table of sealed types.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import digest, require

AU = "sealed Au = (* I I) by grant\nfn grant(I)->Au:(tup $0 7)\n"
ACT = "fn ok(Au)->B:(== (.1 $0) 7)\nfn act(I Au)->I ? (@ok $1):$0\n"
ID = "sealed Id = I by id\nfn id(I)->Id:$0\n"
KEY = "sealed Key = S by fresh\nadt Who = Nobody | User(Key I) | Many([Key])\nfn fresh(I)->Key:(i64_to_str $0)\n"
UNITS = "sealed Meters = I by m\nsealed Seconds = I by s\nfn m(I)->Meters:$0\nfn s(I)->Seconds:$0\n"
RES = "adt Res = No(S) | Yes(I)\nsealed Good = Res by check\nfn check(I)->Good:(if (> $0 3) (Yes $0) (No \"small\"))\nfn use(Good)->I:(match $0 ((No _) 0) ((Yes n) n))\n"
TREE = "adt T = Leaf(I) | Node(T T)\nsealed Sum = (* I I) by total\n"
WHY = "sealed Why = S by why\nfn why(S)->Why:$0\n"

# One program each. Everything below the first lines has to build strictly.
TAKEN = {
    "read": AU + "fn open(Au)->(* I I):$0\nfn sum([Au])->I:(fold $0 0 @add)\nfn add(I Au)->I:(sadd $0 (.0 $1))\nfn first([Au])->(O Au):(list_get $0 0)",
    "keep": AU + "fn keep([Au] Au)->[Au]:(list_push $0 $1)\nfn all([I])->[Au]:(map $0 @grant)\nfn put({I Au} Au)->{I Au}:(map_put $0 (.0 $1) $1)\n"
                 "fn has({I Au} I Au)->Au:(get_or $0 $1 $2)\nfn pick(B Au Au)->Au:(if $0 $1 $2)\nfn take(B Au Au)->Au:(sel $0 $1 $2)",
    "loop": AU + "fn find([Au] I)->(O Au):(loop (a $0) (if (== (.0 a) $1) (some a) (next)) none)\n"
                 "fn copy([Au])->[Au]:(loop (a $0) ((xs (list Au))) (next (list_push xs a)) xs)",
    # where one of two values has no seal, neither has what comes of them
    "without": AU + "fn a(B Au)->(* I I):(if $0 $1 (tup 1 2))\nfn b(B Au)->I:(.0 (if $0 (tup 1 2) $1))\nfn c(B B Au)->(* I I):(if $0 $2 (if $1 $2 (tup 1 2)))\n"
                    "fn d([Au] (* I I))->(* I I):(get_or $0 0 $1)\nfn e([I] Au)->(* I I):(loop (x $0) ((a $1)) (next (tup x 1)) a)\n"
                    "fn f([Au])->[(* I I)]:(list_push $0 (tup 1 1))\nfn g([I] Au)->(* I I):(loop (x $0) (if (== x 3) $1 (next)) (tup 0 0))",
    "contract": AU + ACT + "fn go(I)->I:(@act $0 (tup 0 7))".replace("(tup 0 7)", "(@grant 0)"),
    "number": ID + "fn same(Id Id)->B:(& (== $0 $1) (< $0 90))\nfn show(Id)->S:(i64_to_str $0)\nfn which(Id)->I:(case $0 (80 1) (_ 2))\n"
                   "fn low([Id])->[Id]:(filter $0 @small)\nfn small(Id)->B:(< $0 10)\nfn up(Id)->Id:(@id (sadd $0 1))",
    "variants": KEY.replace("by fresh", "by (fresh @old)") + "fn old(S)->Key:$0\nfn who(I)->Who:(if (== $0 0) Nobody (User (@fresh $0) 3))\n"
                "fn name(Who)->S:(match $0 ((Nobody) \"-\") ((User k _) k) ((Many ks) (get_or ks 0 (@old \"x\"))))",
    "of_a_sum": RES + "fn two(I)->[Good]:(list Good (@check $0))",
    "map": "sealed Tab = {S I} by tab\nfn tab(S I)->Tab:(map_put (map_new S I) $0 $1)\nfn at(Tab S)->I:(get_or $0 $1 0)\nfn keys(Tab)->[S]:(map_keys $0)",
    "nested": UNITS + "sealed Run = (* Meters Seconds) by run\nfn run(I I)->Run:(tup (@m $0) (@s $1))\nfn speed(Run)->I:(sdiv_or (.0 $0) (.1 $0) 0)\nfn far(Run)->Meters:(.0 $0)",
    "generic": AU + "fn same[T](T)->T:$0\nfn pair[T](T T)->[T]:(list T $0 $1)\nfn a(I)->Au:(@same (@grant $0))\nfn b(Au Au)->[Au]:(@pair $0 $1)\nfn c(I)->(* I I):(@same (tup $0 1))",
    "fold_of_a_tree": TREE + "fn total(T)->Sum:(cata $0 (tup 0 0) ((Leaf n) (tup n 1)) ((Node a b) (tup (sadd (.0 a) (.0 b)) (sadd (.1 a) (.1 b)))))\n"
                             "fn mean(Sum)->I:(sdiv_or (.0 $0) (.1 $0) 0)",
    "failure": WHY + "fn low(I)->(+ Why I):(if (> $0 1) (ok $0) (err (@why \"bad\")))\nfn a(I)->(+ S I):(let ((x (@low $0)?)) (ok x))\nfn b(I)->(+ Why I):(let ((x (@low $0)?)) (ok x))",
    "recursion": ID + "fn go(Id I)->Id ~ (if (> $1 0) $1 0):(if (<= $1 0) $0 (@go (@id (sadd $0 1)) (- $1 1)))",
    "blocks": AU + "fn go(I)->Au = (cfg (b0 () (%0 call @grant $0) (jmp (b1 %0))) (b1 (Au) (ret ^0)))",
}
# The last line alone is false: without it each of these builds.
REFUSED = {
    "the_plan": AU + ACT + "fn go(I)->I:(@act $0 (tup 0 7))",
    "result": AU + "fn go(I)->Au:(tup $0 7)",
    "in_an_option": AU + "fn go(I)->(O Au):(some (tup $0 7))",
    "changed": AU + "fn go(Au)->Au:(tup (.0 $0) 9)",
    "pushed": AU + "fn go([Au])->[Au]:(list_push $0 (tup 1 2))",
    "listed": AU + "fn go(Au)->[Au]:(list Au $0 (tup 1 2))",
    "branch": AU + "fn go(B Au)->Au:(if $0 $1 (tup 1 2))",
    "other_branch": AU + "fn go(B Au)->Au:(if $0 (tup 1 2) $1)",
    "third_branch": AU + "fn go(B B Au)->Au:(if $0 $2 (if $1 $2 (tup 1 2)))",
    "chosen": ID + "fn go(B Id)->Id:(sel $0 $1 3)",
    "default": AU + "fn go([Au])->Au:(get_or $0 0 (tup 1 2))",
    "fold_start": AU + "fn st(Au I)->Au:$0\nfn go([I])->Au:(fold $0 (tup 1 2) @st)",
    "step": AU + "fn act(Au)->I:(.0 $0)\nfn go([(* I I)])->[I]:(map $0 @act)",
    "beside_a_step": AU + "fn st(I I Au)->I:(sadd $0 (.0 $2))\nfn go([I])->I:(fold $0 0 @st (tup 1 2))",
    "loop_value": AU + "fn go([I] Au)->Au:(loop (x $0) ((a $1)) (next (tup x 1)) a)",
    "loop_end": AU + "fn go([I] Au)->Au:(loop (x $0) (if (== x 3) (tup 0 0) (next)) $1)",
    "in_a_test": AU + "fn act(Au)->I:(.0 $0)\ntest t:(assert (== (@act (tup 1 2)) 1))",
    "in_a_contract": AU + "fn ok(Au)->B:(== (.1 $0) 7)\nfn go(I (* I I))->I ? (@ok $1):$0",
    "in_a_promise": AU + "fn ok(Au)->B:(== (.1 $0) 7)\nfn go(I)->(* I I) ! (@ok $ret):(tup $0 7)",
    "in_a_measure": ID + "fn size(Id)->I:$0\nfn go(I)->I ~ (@size $0):(if (<= $0 0) 0 (@go (- $0 1)))",
    "number": ID + "fn open(Id)->I:$0\nfn go()->I:(@open 80)",
    "arithmetic": ID + "fn go(Id)->Id:(sadd $0 1)",
    "recursion": ID + "fn go(Id I)->Id ~ (if (> $1 0) $1 0):(if (<= $1 0) $0 (@go (sadd $0 1) (- $1 1)))",
    "variant": KEY + "fn go(I)->Who:(if (== $0 0) Nobody (User \"root\" 3))",
    "list_in_a_variant": KEY + "fn go([S])->Who:(Many $0)",
    "sum": RES + "fn go()->I:(@use (Yes 1))",
    "key": "sealed Id = S by id\nfn id(S)->Id:$0\nfn go({Id I})->{Id I}:(map_put $0 \"x\" 1)",
    "map": "sealed Tab = {S I} by tab\nfn tab(S I)->Tab:(map_put (map_new S I) $0 $1)\nfn go(Tab)->Tab:(map_put $0 \"x\" 1)",
    "other_unit": UNITS + "fn wait(Seconds)->I:$0\nfn go(I)->I:(@wait (@m $0))",
    "other_unit_in_a_list": UNITS + "fn go([Meters])->[Seconds]:$0",
    "maker_of_another": UNITS + "sealed Run = (* Meters Seconds) by run\nfn run(I I)->Run:(tup (@m $0) $1)",
    "generic": AU + "fn same[T](T)->T:$0\nfn go(I)->Au:(@same (tup 1 $0))",
    "generic_pair": AU + "fn pair[T](T T)->[T]:(list T $0 $1)\nfn go(Au)->[Au]:(@pair $0 (tup 1 2))",
    "generic_pair_turned": AU + "fn pair[T](T T)->[T]:(list T $0 $1)\nfn go(Au)->[Au]:(@pair (tup 1 2) $0)",
    "fold_of_a_tree": TREE + "fn total(T)->Sum:(tup 1 1)\nfn go(T)->Sum:(cata $0 (@total $0) ((Leaf n) (tup n 1)) ((Node a b) a))",
    "failure": WHY + "fn go(I)->(+ Why I):(if (> $0 1) (ok $0) (err \"bad\"))",
    "passed_failure": WHY + "fn low(I)->(+ S I):(if (> $0 1) (ok $0) (err \"bad\"))\nfn go(I)->(+ Why I):(let ((x (@low $0)?)) (ok x))",
    "blocks": AU + "fn go(I)->Au = (cfg (b0 () (%0 tup $0 $0) (jmp (b1 %0))) (b1 ((* I I)) (ret ^0)))",
    "no_maker": "sealed Au = (* I I) by nobody\nfn go(Au)->I:(.0 $0)",
    "generic_maker": "sealed Au = (* I I) by mk\nfn mk[T](T)->Au:(tup 1 2)",
    "table_by_hand": "fn grant(I)->I:$0\nfn __seal.table()->S:\"sealed Au = (* i i) by (grant)\"",
}
# files in the order in which they are built: name, source, whether it builds
MODULES = [
    ("rights.bfc", AU.replace("(I)->Au:(tup $0 7)", "(I I)->(O Au):(if (> $1 5) none (some (tup $0 $1)))") +
     "fn act(I Au)->I:(sadd $0 (.1 $1))\nfn plain(I)->I:(sadd $0 1)\nfn many([Au])->I:(list_len $0)", True),
    ("mid.bfc", '!use "rights.bf" (@act)\nfn twice(I Au)->I:(@act (@act $0 $1) $1)\nfn box(Au)->[Au]:(list Au $0)', True),
    ("names.bfc", '!use "rights.bf" (@act)\nalias other = @act\nfn two(I)->I:(sadd $0 2)', True),
    ("top.bfc", '!use "rights.bf" *\n!use "mid.bf" (@twice @box)\nfn go(I)->I:(match (@grant 1 $0) ((_) 0) ((a) (@twice $0 a)))\n'
     "fn n(I)->I:(match (@grant 1 $0) ((_) 0) ((a) (@many (@box a))))\nfn keep(Au)->Au:$0\ntest t:(assert (& (== (@go 2) 6) (== (@n 2) 1)))", True),
    ("unused.bfc", '!use "rights.bf" (@plain)\ntype Au = (* I I)\nfn go(I Au)->I:(sadd (@plain $0) (.0 $1))', True),
    ("prefix.bfp", '!use "rights.bf" *\n\n!fn go(I)->I\n  %a = @grant $0 1\n  ret (match %a ((_) 0) ((a) (@act $0 a)))\n\n!fn first(Au)->I\n  ret (.0 $0)', True),
    ("direct.bfc", '!use "rights.bf" (@act)\nfn go(I)->I:(@act $0 (tup 1 2))', False),
    ("one_module_on.bfc", '!use "mid.bf" *\nfn go(I)->I:(@twice $0 (tup 1 2))', False),
    ("another_name.bfc", '!use "names.bf" (@other)\nfn go(I)->I:(@other $0 (tup 1 2))', False),
    ("own_alias.bfc", '!use "rights.bf" (@act)\nalias h = @act\nfn go(I)->I:(@h $0 (tup 1 2))', False),
    ("declared_again.bfc", '!use "rights.bf" (@act)\ntype Au = (* I I)\nfn go(I Au)->I:(@act $0 $1)', False),
    ("other_makers.bfc", '!use "rights.bf" (@act)\nsealed Au = (* I I) by mine\nfn mine(I)->Au:(tup $0 $0)\nfn go(I)->I:(@act $0 (@mine $0))', False),
    ("prefix_direct.bfp", '!use "rights.bf" *\n\n!fn go(I)->I\n  ret (@act $0 (tup 1 2))', False),
]


def seals(cli, guest, tmp):
    hashes = digest(cli), digest(guest)
    env = {**{k: v for k, v in os.environ.items() if not k.startswith("BAIFAI_")}, "BAIFAI_COMPILER": str(guest), "BAIFAI_MAX_MEMORY": "2048"}

    def command(*args):
        done = subprocess.run([str(cli), *map(str, args)], cwd=tmp, env=env, capture_output=True, text=True, timeout=300)
        return done.returncode, done.stdout, done.stderr

    def build(name, source):
        file = tmp / name
        file.write_text(source)
        image = file.with_suffix(".bf")
        code, out, err = command("build-total", file.name, image.name, "--json")
        reply = json.loads(out or err)
        require(reply["success"] == image.exists() == (code == 0), (name, reply))
        return reply

    def refusal(name, reply):
        error = reply["diagnostics"][0]
        require(not reply["success"] and error["code"] == "E_SEALED", (name, reply))
        return dict(name=name, strict="E_SEALED", message=error["message"])

    def ids(name):
        reply = json.loads(command("inspect", name, "--json")[1])
        named = {k: v for k, v in reply["aliases"].items() if k != "__seal.table"}
        # the name of a helper that the compiler makes says the types that it is for
        return {k: v for k, v in named.items() if not k.startswith("__") and "$" not in k}, sorted(set(named.values()))

    def taken(name):
        raw = "!bf2 taken\n" + TAKEN[name] + "\n"
        reply = build(name + ".bfc", raw)
        require(reply["success"] and reply["total_proven"], (name, reply))
        # The seal costs nothing: each function is the one that it is with an ordinary name for the type.
        plain = "".join((line.split(" by ")[0].replace("sealed ", "type ", 1) if line.startswith("sealed ") else line) + "\n" for line in raw.split("\n"))
        require(build(name + "_plain.bfc", plain)["success"] and ids(name + ".bf") == ids(name + "_plain.bf"), (name, "another program than without the seal"))
        return dict(name=name, strict="proven", program_id=reply["program_id"])

    def refused(name):
        source = "!bf2 refused\n" + REFUSED[name] + "\n"
        row = refusal(name, build("no_" + name + ".bfc", source))
        # the same with an ordinary name for the type is an ordinary program, so only the seal stands against it
        if name not in ("no_maker", "generic_maker", "table_by_hand", "in_a_measure"):
            plain = "\n".join(line.split(" by ")[0].replace("sealed ", "type ", 1) if line.startswith("sealed ") else line for line in source.split("\n"))
            file = tmp / ("open_" + name + ".bfc")
            file.write_text(plain)
            require(json.loads(command("assemble", file.name, file.with_suffix(".bf").name, "--json")[1])["success"], (name, "wrong in another way too"))
        return row

    def modules():
        rows = []
        for name, source, builds in MODULES:
            reply = build(name, ("!bf2p " if name.endswith("p") else "!bf2 ") + name.split(".")[0] + "\n" + source + "\n")
            rows.append(dict(name=name, strict="proven") if builds and reply["success"] else refusal(name, reply))
            require(builds == reply["success"], (name, reply))
        tests = json.loads(command("run", "top.bf", "--json")[1])["tests"]
        require([t["status"] for t in tests] == ["passed"], tests)
        # What is printed from the finished module no longer says what is sealed, so it is no source.
        text, wire = command("compact", "mid.bf")[1], command("inspect", "mid.bf")[1]
        require("__seal.table" in text and "__seal.table" in wire, "no table")
        rows.append(refusal("printed.bfc", build("printed.bfc", text)))
        rows.append(refusal("printed.json", build("printed.json", wire)))
        rows.append(refusal("escaped.json", build("escaped.json", wire.replace("__seal.table", "\\u005f_seal.table"))))
        edit = dict(operations=[dict(op="set_alias", alias="thrice", target="@twice")])
        for name, change, done in (("edit", edit, False), ("no_edit", dict(operations=[]), True)):
            (tmp / (name + ".json")).write_text(json.dumps(change))
            for verb in ("patch", "commit"):
                code, out, err = command(verb, "mid.bf", name + ".json", f"{name}_{verb}.bf", "--json")
                require((code == 0) == (tmp / f"{name}_{verb}.bf").exists() == done and ("E_SEALED" in out + err) != done, (name, verb, out, err))
                rows.append(dict(name=f"{verb}_{name}", strict="taken" if done else "E_SEALED"))
        return rows

    with ThreadPoolExecutor(6) as pool:
        linked = pool.submit(modules)
        rows = list(pool.map(taken, TAKEN)) + list(pool.map(refused, REFUSED)) + linked.result()
    require(len(rows) == len(TAKEN) + len(REFUSED) + len(MODULES) + 7 and hashes == (digest(cli), digest(guest)), "missing case, or the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], results=rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(seals(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
