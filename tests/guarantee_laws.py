"""Elementary laws that the guest prover has to know, each beside a twin that is false, and proofs that rest on a test of the function's own result.

Run python3 -B tests/guarantee_laws.py target/cli/baifai target/baifai/rebuilt.bf.
A strict build covers all inputs of the functions below, for termination, traps and the written contracts. The laws are those of the operations as the
language describes them: no length exceeds 2^62 - 1, and two calls with an effect may answer differently. VM and native code are not compared with them here.
"""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantees import digest, require

GROW = "fn grow([I] I)->[I]:(list_push (list_push $0 $1) 0)\n"
PAST = "fn past([I] I)->I ? (>= $1 0) ! (<= $ret (list_len $0)):(ssub (list_len $0) $1)\n"
SAY = "fn say(I)->I eff(io.out) ! (>= $ret 0):(do (emit $0) 3)\n"
# name: source of `law`, source of its twin. The second differs in one place and is false, or true only if two readings of the outside agree
LAWS = {
    "itself": ("fn law([I])->B ! $ret:(== $0 $0)", "fn law([I] [I])->B ! $ret:(== $0 $1)"),
    "pushed_length": ("fn law([S] S)->[S] ! (== (list_len $ret) (+ (list_len $0) 1)):(list_push $0 $1)",
                      "fn law([S] S)->[S] ! (== (list_len $ret) (+ (list_len $0) 1)):(if (== $1 \"kW7q\") $0 (list_push $0 $1))"),
    "pushed_last": ("fn law([I] I)->O<I> ! (== $ret (some $1)):(list_get (list_push $0 $1) (list_len $0))",
                    "fn law([I] I)->O<I> ! (== $ret (some $1)):(list_get (list_push $0 $1) (ssub (list_len $0) 1))"),
    "through_a_call": (GROW + "fn law([I] I)->I ! (== $ret 2):(- (list_len (@grow $0 $1)) (list_len $0))",
                       GROW + "fn law([I] I)->I ! (== $ret 1):(- (list_len (@grow $0 $1)) (list_len $0))"),
    "remainder": ("fn law(I I)->I ? (& (>= $0 0) (> $1 0)) ! (& (>= $ret 0) (< $ret $1)):(% $0 $1)",
                  "fn law(I I)->I ? (& (>= $0 0) (> $1 0)) ! (& (>= $ret 0) (< $ret (- $1 1))):(% $0 $1)"),
    "remainder_below_zero": ("fn law(I)->I ! (& (> $ret -12) (< $ret 12)):(% $0 12)", "fn law(I)->I ! (& (>= $ret 0) (< $ret 12)):(% $0 12)"),
    "parts_of_a_division": ("fn law(I)->B ! $ret:(== (+ (* (/ $0 60) 60) (% $0 60)) $0)", "fn law(I)->B ! $ret:(== (+ (* (/ $0 60) 60) (% $0 59)) $0)"),
    "low_bits": ("fn law(I)->B ! $ret:(== (w+ (<< (>>> $0 8) 8) (band $0 255)) $0)", "fn law(I)->B ! $ret:(== (w+ (<< (>>> $0 8) 8) (band $0 127)) $0)"),
    "written_key": ("fn law({S I} S I)->I ! (== $ret $2):(get_or (map_put $0 $1 $2) $1 0)", "fn law({S I} S S I)->I ! (== $ret $3):(get_or (map_put $0 $1 $3) $2 0)"),
    "other_key": ("fn law({S I} S S I)->B ? (!= $1 $2) ! $ret:(== (map_get (map_put $0 $1 $3) $2) (map_get $0 $2))",
                  "fn law({S I} S S I)->B ! $ret:(== (map_get (map_put $0 $1 $3) $2) (map_get $0 $2))"),
    "deleted_key": ("fn law({I I} I)->O<I> ! (== $ret (none O<I>)):(map_get (map_del $0 $1) $1)", "fn law({I I} I I)->O<I> ! (== $ret (none O<I>)):(map_get (map_del $0 $1) $2)"),
    "set_keeps_the_length": ("fn law([I] I I)->[I] ! (== (list_len $ret) (list_len $0)):(match (list_set $0 $1 $2) ((_) $0) ((r) r))",
                             "fn law([I] I I)->[I] ! (== (list_len $ret) (list_len $0)):(match (list_set $0 $1 $2) ((_) (list_push $0 $2)) ((r) r))"),
    "joined_length": ("fn law(S S)->I ! (== $ret (+ (str_len $0) (str_len $1))):(str_len (str_concat $0 $1))",
                      "fn law(S S)->I ! (== $ret (+ (str_len $0) (str_len $0))):(str_len (str_concat $0 $1))"),
    "mapped_length": ("fn inc(I)->I:(w+ $0 1)\nfn law([I])->[I] ! (== (list_len $ret) (list_len $0)):(map $0 @inc)",
                      "fn pos(I)->B:(> $0 -900001)\nfn law([I])->[I] ! (== (list_len $ret) (list_len $0)):(filter $0 @pos)"),
    "contract_of_a_call": (PAST + "fn law([I])->I ! (<= $ret (list_len $0)):(@past $0 7)", PAST + "fn law([I])->I ! (< $ret (list_len $0)):(@past $0 0)"),
    "one_reading": ("fn law(S)->I eff(fs.read) ! (== $ret 1):(let ((x (fs_read $0))) (if (== x x) 1 2))",
                    "fn law(S)->I eff(fs.read) ! (== $ret 1):(if (== (fs_read $0) (fs_read $0)) 1 2)"),
    "read_length": ("fn law(S)->I eff(fs.read) ! (> $ret 0):(match (fs_read $0) ((_) 1) ((b) (+ (bytes_len b) 1)))",
                    "fn law(S)->I eff(fs.read) ! (> $ret 0):(match (fs_read $0) ((_) 1) ((b) (bytes_len b)))"),
    "two_times": ("fn law()->I eff(clock) ! (== $ret 0):(let ((a (clock_now))) (ssub a a))", "fn law()->I eff(clock) ! (== $ret 0):(ssub (clock_now) (clock_now))"),
    "two_draws": ("fn law()->I eff(rand) ! (== $ret 0):(let ((a (rand_i64))) (bxor a a))", "fn law()->I eff(rand) ! (== $ret 0):(bxor (rand_i64) (rand_i64))"),
    "promise_of_an_effect": (SAY + "fn law(I)->I eff(io.out) ! (>= $ret 0):(@say $0)", SAY + "fn law(I)->I eff(io.out) ! (== $ret 3):(@say $0)"),
}
# name: source, whether only a test or limit of the own result keeps the postcondition of `f`. A planted mistake in the computation stays proven exactly then.
RESTS = {
    "tested": ("fn f([I] I)->[I] ! (> (list_len $ret) (list_len $0)):(let ((r (filter (list_push $0 $1) @pos))) (if (> (list_len r) (list_len $0)) r (list_push $0 0)))\nfn pos(I)->B:(> $0 0)", True),
    "limited": ("fn f(I)->I ! (& (>= $ret 0) (<= $ret 9)):(clamp (w* $0 7) 0 9)", True),
    "recursive": ("fn f(I I)->I ? (>= $0 0) ~ $0 ! (>= $ret 0):(if (== $0 0) (let ((r (w* $1 3))) (if (>= r 0) r 0)) (@f (- $0 1) (w+ $1 $0)))", True),
    "computed": ("fn f([I] I)->[I] ! (> (list_len $ret) (list_len $0)):(list_push $0 $1)", False),
    "cases": ("fn f(I)->I ! (>= $ret 0):(if (< $0 0) 0 $0)", False),
    "found": ("fn f([I] I)->I ! (& (>= $ret -1) (< $ret (list_len $0))):(loop (x $0 i) (if (== x $1) i (next)) -1)", False),
}


def laws(cli, guest, folder):
    hashes = digest(cli), digest(guest)

    def build(name, source):
        src, strict = folder / f"{name}.bfc", folder / f"{name}.bf"
        src.write_text(f"!bf2 trial\n{source}\n")
        env = dict(os.environ, BAIFAI_COMPILER=str(guest))
        run = subprocess.run([cli, "build-total", src, strict, "--no-cache", "--json", "--full"], env=env, stdout=subprocess.PIPE, timeout=100)
        reply = json.loads(run.stdout)
        require(run.returncode == (0 if reply["success"] else 1) and strict.exists() == reply["success"] and not reply.get("omitted"), (name, reply))
        # A proof that a sample overrules is a hole in the prover, whatever the build says in the end.
        require(not any("overruled_proof" in (d.get("details") or {}) for d in reply["diagnostics"]), (name, reply))
        return reply

    def pair(name):
        law, twin = (build(f"{name}_{i}", source) for i, source in enumerate(LAWS[name]))
        require(law["success"] and law["total_proven"] and not law["holes"] and law["guest"]["cross_checked"], (name, law["diagnostics"]))
        require(not twin["success"] and [d.get("alias") for d in twin["diagnostics"]] == ["law"], (name, "the false twin", twin["diagnostics"]))
        code = twin["diagnostics"][0]["code"]
        require(code in ("E_COUNTEREXAMPLE", "E_TOTAL_UNPROVEN", "E_TOTAL_UNPROVEN_EFFECT_FN"), (name, code))
        return dict(name=name, law="proven", twin=code)

    def rests(name):
        source, named = RESTS[name]
        reply = build(name, source)
        require(reply["success"] and reply.get("self_tested", []) == (["f"] if named else []), (name, reply.get("self_tested"), reply["diagnostics"]))
        return dict(name=name, strict="proven", self_tested=named)

    with ThreadPoolExecutor(6) as pool:
        rows = list(pool.map(pair, LAWS)) + list(pool.map(rests, RESTS))
    require(len(rows) == len(LAWS) + len(RESTS) == 26 and hashes == (digest(cli), digest(guest)), "missing law, or the toolchain changed during the checks")
    return dict(cli_sha256=hashes[0], guest_sha256=hashes[1], results=rows)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(laws(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), Path(tmp))))
