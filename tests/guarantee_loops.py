"""The cut at a loop in the guest verifier: loops that it proves, and planted faults that it must never prove.

Run python3 -B tests/guarantee_loops.py target/cli/baifai target/baifai/rebuilt.bf.
A strict build covers all inputs of the functions below, for termination, traps and the written contracts. Replays cover the listed inputs only.
Each fault sits behind a number that no sample is likely to draw, or is one that only the cut itself can let through.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import digest, require

AT = "fn at(Bytes I)->I ? (& (>= $1 0) (< $1 (bytes_len $0))):(match (byte_at $0 $1) ((_) 0) ((c) c))\n"


def blocks(head, step, start="$0", sig="(I)->I", swap=False):
    """A loop over one number, written in blocks: what `loop` in the source can't say."""
    go, stop = ("b3", "b2") if swap else ("b2", "b3")
    return (f"fn check{sig}:(cfg (b0 () (jmp (b1 {start}))) (b1 (I) loop {head} (br %2 ({go}) ({stop})))"
            f" (b2 () {step} (jmp (b1 %3))) (b3 () (ret %0)))")


# name: source, arguments of fixed calls with their results
PROVEN = {
    "stop": (AT + "fn check(Bytes)->B:(loop (i 0 (bytes_len $0)) (if (< (@at $0 i) 58) (next) false) true)",
             [('b"3132"', "true"), ('b"3141"', "false"), ('b""', "true")]),
    "find": ("fn check([I] I)->I ! (& (>= $ret -1) (< $ret (list_len $0))):(loop (x $0 i) (if (== x $1) i (next)) -1)",
             [("(list I 5 6) 6", "1"), ("(list I 5 6) 7", "-1"), ("(list I) 7", "-1")]),
    "sum": ("fn check([I])->I:(loop (x $0) ((s 0)) (next (sadd s x)) s)", [("(list I 1 2 3)", "6"), ("(list I 9223372036854775807 1)", "9223372036854775807")]),
    "down": ("fn check(I)->I ! (>= $ret 0):(loop (i $0 0 -1) (if (== (band i 7) 0) i (next)) 0)",
             [("13", "8"), ("7", "0"), ("-9223372036854775808", "0"), ("9223372036854775807", "9223372036854775800")]),
    "from": (AT + "fn check(Bytes I)->I ? (>= $1 0) ! (>= $ret -1):(loop (i $1 (bytes_len $0)) (if (== (@at $0 i) 32) (next) i) -1)",
             [('b"202041" 0', "2"), ('b"20" 9223372036854775807', "-1")]),
    "step": ("fn check(I I)->I:(loop (i $0 $1 3) ((n 0)) (next (sadd n 1)) n)",
             [("0 10", "4"), ("-9223372036854775808 -9223372036854775801", "3"), ("9223372036854775800 9223372036854775807", "3"), ("5 5", "0"), ("9223372036854775807 -9223372036854775808", "0")]),
    "step_down": ("fn check(I I)->I:(loop (i $0 $1 -5) ((n 0)) (next (sadd n 1)) n)",
                  [("10 0", "2"), ("-9223372036854775801 -9223372036854775808", "2"), ("-9223372036854775808 9223372036854775807", "0")]),
    "jump": ("fn check(Bytes)->I:(loop (c $0 i) ((n 0)) (if (== c 92) (next_at (sadd i 2) n) (next (sadd n 1))) n)",
             [('b"615c62"', "1"), ('b"5c"', "0")]),
    "nested": ("fn check([I])->I ! (>= $ret -1):(loop (a $0 i) (if (loop (j (+ i 1) (list_len $0)) (if (== (get_or $0 j 0) a) true (next)) false)"
               " i (next)) -1)", [("(list I 1 2 1)", "0"), ("(list I 1 2 2)", "1"), ("(list I 1 2 3)", "-1")]),
    "outer": ("fn check(I I)->I:(loop (i 0 $0) ((n 0)) (loop (j i $1) ((m n)) (if (== m 77) m (next (sadd m 1))) (next m)) n)",
              [("3 4", "9"), ("100 1000", "77")]),
    "two": ("fn check([I] I)->I:(let ((a (loop (x $0) ((n 0)) (next (bxor n x)) n))) (loop (i 0 $1) ((n a)) (next (bxor n i)) n))",
            [("(list I 4 1) 3", "6")]),
    "by_hand": (blocks("inv=%1 dec=%0 (%0 copy ^0) (%1 ge %0 0) (%2 gt %0 0)", "(%3 sub %0 1)", sig="(I)->I ? (>= $0 0) ! (== $ret 0)"),
                [("9", "0"), ("0", "0")]),
}
# name: source, the kind of refusal, and arguments that show the fault if there is one: a code is what then stops the program, a word is the obligation left open
REFUSED = {
    "still": (blocks("dec=%1 (%0 copy ^0) (%1 copy ^0) (%2 gt %0 1000003)", "(%3 copy %0)"), "E_DEC_NOT_DECREASING", "1000004"),
    "grows": (blocks("dec=%0 (%0 copy ^0) (%2 eq %0 1000003)", "(%3 add %0 1)"), "E_DEC_NOT_DECREASING", "1000003"),
    "negative": (blocks("dec=%0 (%0 copy ^0) (%2 eq %0 -1000003)", "(%3 sub %0 1)"), "E_DEC_NEGATIVE", "-1000003"),
    "invariant_at_entry": (blocks("inv=%1 dec=%0 (%0 copy ^0) (%1 ne %0 1000003) (%2 gt %0 0)", "(%3 sub %0 1)"), "E_LOOP_INVARIANT", "1000003"),
    "invariant_next_round": (blocks("inv=%1 dec=%0 (%0 copy ^0) (%1 ge %0 1000003) (%2 gt %0 0)", "(%3 sub %0 1)",
                                    sig="(I)->I ? (> $0 1000003)"), "E_LOOP_INVARIANT", "1000004"),
    "swapped": (blocks("dec=%0 (%0 copy ^0) (%2 gt %0 0)", "(%3 sub %0 1)", swap=True), "E_OVERFLOW", "-9223372036854775808"),
    # The inner loop ends with the outer number as it was, so the outer one stands still.
    "outer_still": ("fn check(I)->I:(cfg (b0 () (jmp (b1 $0))) (b1 (I) loop dec=%0 (%0 copy ^0) (%1 gt %0 1000003) (br %1 (b2) (b5)))"
                    " (b2 () (jmp (b3 3))) (b3 (I) loop dec=%2 (%2 copy ^0) (%3 gt %2 0) (br %3 (b4) (b6)))"
                    " (b4 () (%4 sub %2 1) (jmp (b3 %4))) (b5 () (ret %0)) (b6 () (jmp (b1 %0))))", "E_DEC_NOT_DECREASING", "1000004"),
    "no_measure": (blocks("(%0 copy ^0) (%2 gt %0 0)", "(%3 sub %0 1)"), "E_DIVERGE", None),
    "fact_kept": ("fn check([I])->I ! (!= $ret 1000003):(loop (x $0) ((n 0)) (next (sadd n 1)) n)", "postcondition", None),
    "start_kept": ("fn check(I)->I ! (== $ret 0):(loop (i 0 $0) ((n 0)) (if (== i 1000003) 1 (next n)) n)", "postcondition", None),
    "start_kept_inside": ("fn check(I I)->I ! (!= $ret 1000003):(loop (i 0 $0) ((n 0)) (loop (j 0 $1) ((m n)) (next (sadd m 1)) (next m)) n)",
                          "postcondition", None),
    "value": ("fn check([I])->I ! (!= $ret 1000003):(loop (x $0) (if (> x 5) x (next)) 0)", "E_POSTCONDITION", "(list I 1000003)"),
    "overflow": ("fn check([I])->I:(loop (x $0) ((n 0)) (next (+ n x)) n)", "E_OVERFLOW", "(list I 9223372036854775807 1)"),
    "past_the_end": (AT + "fn check(Bytes)->I:(loop (i 0 (bytes_len $0)) ((n 0)) (next (bxor n (@at $0 (+ i 1)))) n)",
                     "E_PRECONDITION", 'b"00"'),
    "below_zero": (AT + "fn check(Bytes I)->I ? (< $1 (bytes_len $0)):(loop (i $1 -2 -1) ((n 0)) (next (bxor n (@at $0 i))) n)",
                   "E_PRECONDITION", 'b"00" 0'),
    "goes_back": ("fn check([I])->I:(loop (x $0 i) ((n 0)) (if (== x 1000003) (next_at i n) (next n)) n)", "E_TRAP", "(list I 1000003)"),
    "negative_goes_up": ("fn check(I)->I:(loop (i $0 0 -1) ((n 0)) (if (== i 1000003) (next_at 1000004 n) (next n)) n)", "E_TRAP", "1000003"),
}


def loops(cli, guest, folder):
    hashes = digest(cli), digest(guest)

    def command(*args):
        run = subprocess.run([cli, *args, "--json", "--full"], env=dict(os.environ, BAIFAI_COMPILER=str(guest)), stdout=subprocess.PIPE, timeout=100)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1) and not reply.get("omitted"), (args, reply))
        return reply

    def write(name, source, tests=()):
        src = folder / f"{name}.bfc"
        src.write_text("\n".join(["!bf2 trial", source, *(f"test t{i}:{t}" for i, t in enumerate(tests)), ""]))
        return src, src.with_suffix(".bf"), src.with_suffix(".cert.bf")

    def proven(name):
        source, cases = PROVEN[name]
        src, image, strict = write(name, source, [f"(assert (== (@check {args}) {result}))" for args, result in cases])
        raw, reply = command("assemble", src, image), command("build-total", src, strict, "--no-cache")
        require(raw["success"] and reply["success"] and reply["total_proven"] and not reply["holes"] and reply["guest"]["cross_checked"]
                and reply["program_id"] == raw["program_id"] and all(v["certificate"]["status"] == "proven" for v in reply["verification"]), (name, reply))
        for file in (image, strict):
            tests = command("run", file)["tests"]
            require(len(tests) == len(cases) and all(t["status"] == "passed" for t in tests), (name, tests))
        return dict(name=name, strict="proven", program_id=raw["program_id"], vm_calls=2 * len(cases))

    def refused(name):
        source, reason, witness = REFUSED[name]
        src, image, strict = write(name, source)
        raw = command("assemble", src, image)
        if reason == "E_DIVERGE":
            require(not raw["success"] and raw["diagnostics"][0]["code"] == reason and not image.exists(), (name, raw))
            return dict(name=name, strict="not built", reason=reason)
        require(raw["success"], (name, raw))
        if witness is not None:
            shown, other, _ = write(name + "_witness", source, [f"(assert (== (@check {witness}) (@check {witness})))"])
            require(command("assemble", shown, other)["success"], name)
            test = command("run", other)["tests"][0]
            require(test["status"] != "passed" and reason in json.dumps(test), (name, test))
        reply = command("build-total", src, strict, "--no-cache")
        require(not reply["success"] and not strict.exists() and not reply.get("total_proven"), (name, reply))
        # A proof that a sample overrules is a hole in the prover, whatever the build says in the end.
        require(not any("overruled_proof" in (d.get("details") or {}) for d in reply["diagnostics"]), (name, reply))
        error = reply["diagnostics"][0]
        if reason.startswith("E_"):
            require(error["code"] in ("E_COUNTEREXAMPLE", "E_TOTAL_UNPROVEN"), (name, error))
        else:
            require(error["code"] == "E_TOTAL_UNPROVEN" and error["details"]["obligation"] == reason, (name, error))
        return dict(name=name, strict=error["code"], reason=reason)

    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(proven, PROVEN)) + list(pool.map(refused, REFUSED))
    require(len(rows) == len(PROVEN) + len(REFUSED) == 29 and hashes == (digest(cli), digest(guest)), "missing loop, or the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], results=rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(loops(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
