#!/usr/bin/env python3
"""Does anything notice a wrong prover? Each one below is toolchain/verifier.bfc or toolchain/linear.bfc with one rule broken. A stored control that must be refused (evolution/proof_controls.json) has to
expose it: the wrong prover accepts the control, or only the samples after the proof stop it. The unchanged prover is built the same way and must refuse them all without that help.

    python3 -B tests/wrong_provers.py COMMAND COMPILER.bf NATIVE NATIVE_RT.bf [NAME...] [--jobs N]

`make wrong-provers` runs it, in about a minute, and the gate does. A text that isn't there exactly once ends the run, so whoever rewrites a rule also says here how it can be wrong. New rules come with two wrong versions of their own. A test harness, not part of the product.
"""
import argparse, concurrent.futures as cf, json, os, pathlib, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
# Reads modules and says for each whether the strict gate takes it. A whole command would take longer to build, and adds nothing that decides.
JUDGE = """!bf2 wrong
fn each([S] I S)->S eff(fs.read) ? (>= $1 0) ~ (ssub (list_len $0) $1):
  (match (list_get $0 $1)
    ((_) $2)
    ((name) (@each $0 (+ $1 1) (str_concat $2 (match (fs_read name)
      ((_) "MISSING\\n")
      ((b) (match (@verify_strict_total_bf b (list S)) ((e) (str_concat e "\\n")) ((_) "PROVEN\\n"))))))))
fn cli_main([S])->(* I [(* S Bytes)] Bytes Bytes) eff(fs.read):(tup 0 (list (* S Bytes)) (str_to_bytes (@each $0 1 "")) b"")
!use "verifier.bf" (@verify_strict_total_bf)
"""
OPERANDS = "(tup kind (.1 a) (.1 b))"; KINDS = "(kind (+ (* 4 (.1 $1)) (+ (* 2 (- (.0 a) 2)) (- (.0 b) 2))))"
WRONG = {   # name: (what is wrong, the texts and what replaces them)
    "literals share a fact": ("$0 == 1 and $0 == 2 are one fact", ("(tup 84 x y)\n", "(tup 84 x 0)\n"), ("(tup 84 y x)\n", "(tup 84 y 0)\n")),
    "parameters share a fact": ("$0 == $1 and $0 == $2 are one fact", ("(if (<= x y) (tup 85 x y) (tup 85 y x))", "(if (<= x y) (tup 85 x 0) (tup 85 y 0))")),
    "not is lost": ("!(a == b) is read as a == b", ("(@dbm_atomic_eq $0 (get_or ops 0 (tup 0 0)) (! $2) $3)", "(@dbm_atomic_eq $0 (get_or ops 0 (tup 0 0)) $2 $3)")),
    "unequal is equal": ("a != b is read as a == b", ("(if (== op 32) $2 (! $2)))\n            $0)))))", "$2)\n            $0)))))")),
    "part of a condition": ("a false conjunction makes its first part false", ("            (@dbm_atomic_eq $0 $1 $2 $3))))))\nfn dbm_atomic_eq",
        "            (if (== (.1 ins) 39) (@dbm_atomic_eq $0 (get_or ops 0 (tup 0 0)) $2 $3) (@dbm_atomic_eq $0 $1 $2 $3)))))))\nfn dbm_atomic_eq")),
    "one way at a join": ("after two ways meet, the facts of one are kept", ("(bfs (@dbm_intersect_bools (map_keys (.3 $0)) 0 (.3 $0) (.3 $1) (map_new SymVar B)))", "(bfs (.3 $0))")),
    "local facts leave": ("facts about local values reach the contract", ("  (if (| (== (.0 $1) 84) (== (.0 $1) 85))\n", "  (if (>= (.0 $1) 0)\n")),
    "operator is lost": ("a / b and a % b are one value", (OPERANDS, "(tup (+ 64 (% kind 4)) (.1 a) (.1 b))")),
    "literal or parameter": ("$0 - 1 and $0 - $1 are one value", (KINDS, "(kind (* 4 (.1 $1)))")),
    "order is lost": ("a - b and b - a are one value", (OPERANDS, "(tup kind (if (< (.1 a) (.1 b)) (.1 a) (.1 b)) (if (< (.1 a) (.1 b)) (.1 b) (.1 a)))")),
    "local operands": ("values of local operands are kept like those of parameters", ("(| (== (.0 a) 2) (== (.0 a) 3)) (| (== (.0 b) 2) (== (.0 b) 3)))\n", "true true)\n"),
        (KINDS, "(kind (+ (* 4 (.1 $1)) (+ (* 2 (band 1 (.0 a))) (band 1 (.0 b)))))")),
    "local bounds leave": ("bounds of local values reach the contract", ("  (if (| (== (.0 $1) 1) (& (>= (.0 $1) 64) (<= (.0 $1) 83)))\n", "  (if (>= (.0 $1) 1)\n")),
    "not zero, one too far": ("what is at most 0 and not 0 is at most -2", ("(s1 (if at_hi (@dbm_constrain_diff $0 v (@i128_zero) 0 (@i128_zero) (tup -1 -1)) $0))",
        "(s1 (if at_hi (@dbm_constrain_diff $0 v (@i128_zero) 0 (@i128_zero) (tup -1 -2)) $0))")),
    "other arm": ("a branch on a literal takes the other arm", ("(| (!= a b) (| (!= (list_len (.0 a)) 0)", "(| (& (!= a b) (!= a a)) (| (!= (list_len (.0 a)) 0)"), ("(if (== (.1 cond) 1) et ef)", "(if (== (.1 cond) 1) ef et)")),
    "callee's precondition": ("a call whose result can't be read needs no precondition", ("(cal_prov (& (== (.0 (.7 cal)) false) known))", "(cal_prov known)")),
    "effects repeat": ("two calls of a function with effects give the same", ("(let ((again (if (== (.4 $1) 0) (@adt_identified_list 4096 $0 $2 0) false))", "(let ((again (@adt_identified_list 4096 $0 $2 0))")),
    "measure stays": ("the next measure may equal this one", ("(down (@adt_emit_in (.1 a1) leaf 34 (list Opd v $4)))", "(down (@adt_emit_in (.1 a1) leaf 35 (list Opd v $4)))")),
    "first range only": ("the inputs to try come from the first way through the precondition", ("(@union_param_bounds $0 (+ $1 1) $2 true (@i128_min $4 (.1 bd)) (@i128_max $5 (.2 bd)))", "(@union_param_bounds $0 (+ $1 1) $2 true $4 $5)")),
    "last input missing": ("all inputs are tried but the last", ("      (if (== $0 $1) (tup out1 (.1 av))\n        (@alloc_i64_range_loop", "      (if (>= $0 (- $1 1)) (tup out1 (.1 av))\n        (@alloc_i64_range_loop")),
    "last variant missing": ("all inputs are tried but those of a sum's last variant", ("(if (>= $3 (list_len $2)) (tup true $4 $5 $7)", "(if (>= $3 (- (list_len $2) 1)) (tup true $4 $5 $7)")),
    "low end, one too far": ("what is at least 0 and not 0 is at least 2", ("(if low (@dbm_constrain_diff (.3 x) 0 k (.1 x) (.2 x) (tup -1 -1))",
        "(if low (@dbm_constrain_diff (.3 x) 0 k (.1 x) (.2 x) (tup -1 -2))")),
    "high end, one too far": ("what is at most 0 and not 0 is at most -2, in the branch itself", ("(@dbm_constrain_diff (.3 x) (.1 x) (.2 x) 0 k (tup -1 -1))",
        "(@dbm_constrain_diff (.3 x) (.1 x) (.2 x) 0 k (tup -1 -2))")),
    "opposite, one too far": ("the opposite of `sum <= 0` is `sum >= 2`", ("fn f_least(Lin)->Lin:(@l_plus (@l_neg $0) 1)", "fn f_least(Lin)->Lin:(@l_plus (@l_neg $0) 2)")),
    "zero is a contradiction": ("`0 <= 0` contradicts itself", ("(if (@l_is_const l) (if (@b_pos (.0 l)) (tup true (.1 $0) (.2 $0)) $0)",
        "(if (@l_is_const l) (if (! (@b_lt (.0 l) (tup 0 0))) (tup true (.1 $0) (.2 $0)) $0)")),
    "rounded too far": ("2 * a <= 3 gives a <= 0", ("(tup (@b_ceil (.0 $0) g) (foldi", "(tup (@b_add (@b_ceil (.0 $0) g) (tup 0 1)) (foldi")),
    "both of one of both": ("if one part of an `or` holds, so does the other", ("(if (| (== a 1) (== b 1)) $1 (if (== a 0) (@p_assume n $1 $2 (.2 f))",
        "(if (== b 1) $1 (if (!= a 2) (@p_assume n $1 $2 (.2 f))")),
    "no work is a proof": ("where nothing is left to look into, the claim holds", ("(if (| (.0 c0) (<= $0 0)) (tup (.0 c0) w0)", "(if (| (.0 c0) (<= $0 0)) (tup true w0)")),
    "fits, one too far": ("2^63 fits into 64 bits", ("(hi (@f_le $0 (@l_plus $1 -9223372036854775807)))",
        "(hi (@f_le $0 (@l_plus (@l_plus $1 -9223372036854775807) -1)))")),
    "corner turned": ("(a - low a) * (b - low b) is at most 0", ("(if (> $6 0) (@l_neg l) l)", "(if (> $6 0) l (@l_neg l))")),
    "every product a square": ("no product is negative", ("(if (== $2 $3) (@at_le x (@l_neg (@l_atom $1))) x)", "(@at_le x (@l_neg (@l_atom $1)))")),
    "remainder, one too far": ("a % d is less than d - 1", ("(let ((gap (@l_plus (@l_mix $2 $4 (@no_lin) 0) -1)) (rest (@l_sub $1 $3)) (r (@l_mix rest $5 (@no_lin) 0)) (q (@l_mix $6 (* $4 $5) (@no_lin) 0)) (size (@l_mix $1 $5 (@no_lin) 0)))\n    ; 0 <=",
        "(let ((gap (@l_plus (@l_mix $2 $4 (@no_lin) 0) -2)) (rest (@l_sub $1 $3)) (r (@l_mix rest $5 (@no_lin) 0)) (q (@l_mix $6 (* $4 $5) (@no_lin) 0)) (size (@l_mix $1 $5 (@no_lin) 0)))\n    ; 0 <=")),
    "division by zero": ("only the one quotient that is too large stops a division", ("(@f_both (.1 over) (@f_not (.0 zero)) (@f_not (.0 over)))",
        "(@f_both (.1 over) (@f_not (.0 over)) (@f_not (.0 over)))")),
    "quotient too large": ("only a divisor of 0 stops a division", ("(@f_both (.1 over) (@f_not (.0 zero)) (@f_not (.0 over)))",
        "(@f_both (.1 over) (@f_not (.0 zero)) (@f_not (.0 zero)))")),
    "wrapped is exact": ("what wraps around is the exact result", ("(if (.0 s) (@d_fit (.1 s) $4)", "(if $5 (@d_fit (.1 s) $4)")),
    "shift keeps the sign": (">>> is read as >>", ("(if (== $2 29) (get_or $3 63 -1) -1)", "(if (>= $2 29) (get_or $3 63 -1) -1)")),
    "shift, one too few": ("a shift to the right goes one bit less far", ("(from (if (== $2 28) (- $1 $4) (+ $1 $4)))", "(from (if (== $2 28) (- $1 $4) (+ $1 (- $4 1))))")),
    "nothing above": ("a part of a number that isn't negative reaches up to its highest bit", ("(& (<= $2 30) (<= (@s_width (@span (.0 $0) $1)) end))", "(<= $2 30)")),
    "one way is enough": ("of two ways only the first is followed", ("(if (.0 one) (@side (- $0 1) $1 (get_or es 1 (tup -1 (list Opd))) (@f_not (.1 top)) $3 (.1 h) (tup p (.1 one))) one)",
        "one")),
    "always the first choice": ("a choice between two sums is the first", ("(@q_if (@q_if (tup (.0 (.1 a)) (.1 f)) (@f_not $1) (.0 e)) $1 (.0 f))",
        "(@q_if (@q_if (tup (.0 (.1 a)) (.1 f)) 0 (.0 e)) $1 (.0 f))")),
    "difference turned": ("w- of a and b and of b and a are one value", ("(case $1 ((22 24 25 26 27 32 33 39 40) true) (_ false))",
        "(case $1 ((22 23 24 25 26 27 32 33 39 40) true) (_ false))")),
    "every position written": ("list_set changes each element", ("  (case (@same_number $1 $2 $6 $4)\n    (1 (tup $5 $1))\n",
        "  (case (@same_number $1 $2 $6 $4)\n    ((1 2) (tup $5 $1))\n")),
    "deleted key stays": ("map_del leaves everything", ("      (case (.0 how)\n        ((89 90)\n",
        "      (case (.0 how)\n        (90 (@adt_look n (.1 o) $2 a $4))\n        (89\n")),
    "every key written": ("map_put changes the value of each key that may be the same", ("(if (== q (tup 1 1)) hit (let", "(if (!= q (tup 1 0)) hit (let")),
    "put always adds": ("map_put makes each map longer", ("(n (if (== (.0 (.0 h)) 1) (tup (if (== (.1 (.0 h)) 1) len (.0 more)) (.1 more)) (@adt_emit_in (.1 more) $3 41 (list Opd (.0 h) len (.0 more)))))",
        "(n more)")),
    "filter keeps all": ("the result of a filter is as long as its list", ("(list Opd (tup 6 (.0 i3)) (tup 6 (.0 i2))))))))) 2 0)", "(list Opd (tup 6 (.0 i3)) (tup 6 (.0 i2))))))))) 1 0)")),
    "step grows unseen": ("a step function makes its list longer by whatever is asked", ("(if (== op 0) false (== (@prove_flat m nd false false true 1 false (tup 2 $3)) 1))", "(!= op 0)")),
    "second part from the start": ("in `a ++ b` the element at i is the one at i of b", ("(tup (tup 2 0) $1) (@adt_minus $1 $2 $5 cut))", "(tup (tup 2 0) $1) (tup $5 $1))")),
}


def run(args, here, seconds=900):
    try: done = subprocess.run([str(a) for a in args], cwd=here, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=seconds)
    except subprocess.TimeoutExpired: sys.exit(f"no end after {seconds} seconds: {args[0]} {args[1]}")
    return done


def made(args, here, what):
    done = run(args, here)
    if done.returncode: sys.exit(f"{what} doesn't build: {(done.stdout + done.stderr)[:600]}")


def prover(name, sources, tools, folder):
    """A program that reads modules with this prover, whose files are `sources`."""
    command, compiler, native, runtime = tools; here = folder / name.replace(" ", "-").replace(",", "").replace("'", ""); here.mkdir(); (here / "judge.bfc").write_text(JUDGE)
    for part, text in sources.items(): (here / f"{part}.bfc").write_text(text)
    shutil.copy(folder / "vm_host.bf", here)
    for part in (*sources, "judge"): made([command, "self-build", f"{part}.bfc", f"{part}.bf", "--compiler", compiler, "--max-steps", "9000000000", "--json"], here, f"{name}: {part}")
    made([native, "--allow", "fs.read", "judge.bf", runtime, "judge"], here, name); (here / "judge").chmod(0o755); return here / "judge"


def exposed(judge, names, folder):
    """The controls that this prover accepts, and those that only a sample stopped. A prover that stops by itself at one of them proves nothing there."""
    done = run([judge, *(f"{n}.bf" for n in names)], folder); said = done.stdout.split("\n")[:-1]
    if len(said) == len(names): return [n + ("" if s == "PROVEN" else " (by a sample)") for n, s in zip(names, said) if s == "PROVEN" or "overruled_proof" in s]
    if "MISSING" in said: sys.exit("a control is missing")
    return [] if len(names) == 1 else exposed(judge, names[:len(names) // 2], folder) + exposed(judge, names[len(names) // 2:], folder)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("tools", nargs=4); ap.add_argument("names", nargs="*"); ap.add_argument("--jobs", type=int, default=3); a = ap.parse_args()
    tools = [pathlib.Path(t).resolve() for t in a.tools]; right = {part: (ROOT / f"toolchain/{part}.bfc").read_text() for part in ("linear", "verifier")}; sources = {"the unchanged prover": right}
    for name, (_, *changes) in WRONG.items():
        texts = dict(right)
        for old, new in changes:
            there = [part for part, text in texts.items() for _ in range(text.count(old))]
            if len(there) != 1: sys.exit(f"{name}: the rule is there {len(there)} times, so this list has to follow the prover: {old[:90]!r}")
            texts[there[0]] = texts[there[0]].replace(old, new)
        if not a.names or name in a.names: sources[name] = texts
    if unknown := set(a.names) - set(WRONG): sys.exit(f"no such wrong prover: {sorted(unknown)}")
    controls = [c for c in json.loads((ROOT / "evolution/proof_controls.json").read_text())["refuse"] if not c.get("guard")]; os.environ["BAIFAI_COMPILER"] = str(tools[1]); missed = []
    with tempfile.TemporaryDirectory(prefix="wrong-provers-") as d, cf.ThreadPoolExecutor(a.jobs) as pool:
        folder = pathlib.Path(d); made([tools[0], "self-build", ROOT / "toolchain/vm_host.bfc", folder / "vm_host.bf", "--compiler", tools[1], "--max-steps", "9000000000", "--json"], ROOT, "vm_host"); names = [c["name"] for c in controls]
        for c in controls: (folder / f"{c['name']}.bfc").write_text("!bf2 control\n" + c["source"] + "\n")
        list(pool.map(lambda n: made([tools[0], "assemble", f"{n}.bfc", f"{n}.bf", "--json"], folder, n), names))
        for name, found in zip(sources, pool.map(lambda name: exposed(prover(name, sources[name], tools, folder), names, folder), sources)):
            print(f"{name:24} {WRONG[name][0] if name in WRONG else 'refuses them all' if not found else 'WRONG'}: {', '.join(found) or ('nothing notices it' if name in WRONG else '')}".rstrip(": "), flush=True)
            if bool(found) is not (name in WRONG): missed.append(name)
    print(f"{len(sources) - 1} wrong provers, {len(names)} controls. {len(missed)} not as they should be" + (f": {', '.join(missed)}" if missed else "")); sys.exit(bool(missed))


if __name__ == "__main__": main()
