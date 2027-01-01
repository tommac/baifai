"""Compile with the guest and require native tail transfers, including explicit CFG joins."""

import argparse
from pathlib import Path
import platform
import subprocess
import tempfile


def source():
    jumps = "\n".join(f"  (b{n} (I) (jmp (b{n + 1} ^0)))" for n in range(3, 51))
    return f"""!bf2 tails
fn chain(I I)->I ~ $0:
 (cfg
  (b0 () (%0 == $0 0) (br %0 b1 b2))
  (b1 () (ret $1))
  (b2 () (%1 w- $0 1) (%2 w+ $1 1) (%3 call @chain %1 %2) (jmp (b3 %3)))
{jumps}
  (b51 (I) (ret ^0)))
fn forwarded(I I)->I ~ $0:
 (cfg
  (b0 () (%0 == $0 0) (br %0 b1 b2))
  (b1 () (ret $1))
  (b2 () (%1 w- $0 1) (%2 w+ $1 1) (%3 call @forwarded %1 %2) (jmp b3))
  (b3 () (jmp (b4 7 %3 %3)))
  (b4 (I I I) (%4 copy ^2) (jmp (b5 %4 ^0)))
  (b5 (I I) (ret ^0)))
fn other(I)->I ~ $0:
 (cfg
  (b0 () (%0 == $0 0) (br %0 b1 b2))
  (b1 () (ret 19))
  (b2 () (%1 w- $0 1) (%2 call @other %1) (jmp (b3 %2 $0)))
  (b3 (I I) (ret ^1)))
fn left(I I I I I I I I I I I I I I)->I ~ $0:
 (if (== $0 0) $1 (@right (w- $0 1) $2 $3 $4 $5 $6 $7 $8 $9 $10 $11 $12 $13 $1 10))
fn right(I I I I I I I I I I I I I I I)->I ~ $0:
 (if (== $0 0) (w+ $1 $14) (@left (w- $0 1) $2 $3 $4 $5 $6 $7 $8 $9 $10 $11 $12 $13 $1))
fn turn(I (* S S I))->(* S S I) ~ $0:
 (if (== $0 0) $1 (@turn (w- $0 1) (tup (.1 $1) (.0 $1) (w+ (.2 $1) 1))))
fn guarded(I)->I ~ $0 ? (!= $0 2):(if (== $0 0) 0 (@guarded (- $0 1)))
fn checked(I)->I ~ $0 ! (| (!= $0 3) (== $ret 42)):(if (== $0 0) 0 (@checked (- $0 1)))
fn measured(I)->I ~ (let ((_ (/ 100 (- $0 2)))) (clamp $0 0 1000)):(if (== $0 0) 0 (@measured (- $0 1)))
fn frozen(I)->I ~ $0:(if (== $0 0) 0 (@stuck $0))
fn stuck(I)->I ~ $0:(if (== $0 0) 0 (@frozen (- $0 1)))
fn cli_main([S])->(* I [(* S Bytes)] S S):
 (let ((arg (get_or $0 1 "")) (n (case arg
   ("chain" (@chain 13000000 11))
   ("forwarded" (@forwarded 13000000 12))
   ("other" (@other 3))
   ("mutual" (@left 4000001 1 2 3 4 5 6 7 8 9 10 11 12 13))
   ("heap" (let ((r (@turn 6000001 (tup (str_concat arg "1") (str_concat arg "2") 0))))
     (if (& (== (.0 r) "heap2") (== (.1 r) "heap1")) (.2 r) -1)))
   ("pre" (@guarded 3))
   ("post" (@checked 3))
   ("dec" (@measured 3))
   (_ (@frozen 3)))))
  (tup 0 (list (* S Bytes)) (i64_to_str n) ""))
"""


def main():
    linux = platform.system() == "Linux"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baifai", default="target/cli/baifai")
    parser.add_argument("--backend", default="target/linux/native" if linux else "target/dripstone/native")
    parser.add_argument("--runtime", default="target/linux/native_linux.bf" if linux else "target/dripstone/native_rt.bf")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        src, module, exe = root / "tails.bfc", root / "tails.bf", root / "tails"
        src.write_text(source())
        subprocess.run([args.baifai, "assemble", src, module], check=True, timeout=90)
        subprocess.run([args.backend, module, args.runtime, exe], check=True, timeout=90)
        exe.chmod(0o700)
        # 13 million ordinary calls would exhaust the 512 MiB native stack.
        checks = {
            "chain": 13000011,
            "forwarded": 13000012,
            "other": 3,
            "mutual": 11 + 4000001 % 13,
            "heap": 6000001,
            "pre": "E_PRECONDITION",
            "post": "E_POSTCONDITION",
            "dec": "E_DIV_ZERO",
            "stuck": "E_DEC_NOT_DECREASING",
        }
        for case, want in checks.items():
            run = subprocess.run([exe, case], capture_output=True, text=True, timeout=30)
            if isinstance(want, int):
                ok = (run.returncode, run.stdout, run.stderr) == (0, str(want), "")
            else:
                ok = run.returncode == 3 and not run.stdout and run.stderr.startswith(want + ":")
            if not ok:
                raise AssertionError((case, want, run))
        print(f"Native tail calls passed {len(checks)} checks on {platform.system()} {platform.machine()}")


if __name__ == "__main__":
    main()
