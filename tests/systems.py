#!/usr/bin/env python3
"""Does `baifai` say the same on two systems? Run the cases of tests/zero.py on each of them, with its own program, then compare the replies.

    python3 tests/systems.py record PROGRAM REPLIES.json [arguments of zero.py: --others, --controls, --files GLOB, ...]
    python3 tests/systems.py compare REPLIES-A.json REPLIES-B.json [--show N]

`zero.py` runs each case twice with the one program. A line of the recording is one command with its exit code, output and the digests of the
files it names. `compare` wants every line equally often on both sides; order does not count, since zero.py runs some cases side by side.
Keys of `evolve keygen` are random and always differ. Do not let both systems work in one shared folder at once: `evolve status` reads the
session file there, and a shared folder may show one system an old state of the other's files.
"""
import collections, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, threading

import zero


def record(program, to, arguments):
    program, plain, out = str(pathlib.Path(program).resolve()), zero.run, open(to, "w")
    one = threading.Lock()  # zero.py runs some cases in two threads
    places = {os.path.realpath(tempfile.gettempdir()), tempfile.gettempdir()}

    def text(b):
        """without what is another in each run: the program, temporary folders and names that zero.py makes from a digest of the path"""
        s = b.decode("utf-8", "backslashreplace").replace(program, "{P}")
        for place in sorted(places, key=len, reverse=True):
            s = s.replace(place, "{T}")
        return re.sub(r"\b[0-9a-f]{10}(?=\.)", "NAME", re.sub(r"zero-[A-Za-z0-9_]{8}", "zero-X", s))

    def run(argv, limit, cwd=zero.ROOT, stdin=subprocess.DEVNULL, env=None):
        r = plain(argv, limit, cwd, stdin, env)
        files = {text(x.encode()): hashlib.sha256(p.read_bytes()).hexdigest()[:16] for x in argv[1:] if (p := pathlib.Path(cwd) / x).is_file()}
        line = json.dumps({"argv": text(" ".join(argv).encode()), "code": r[0], "out": text(r[1]), "err": text(r[2]), "files": files}) + "\n"
        with one:
            out.write(line)
        return r

    zero.run = run
    sys.argv = ["zero.py", program, program, *arguments]
    return zero.main()


def compare(a, b, show):
    x, y = (collections.Counter(open(p)) for p in (a, b))
    for name, only in ((a, x - y), (b, y - x)):
        for line in sorted(only)[:show]:
            r = json.loads(line)
            print(f"only in {name}, {only[line]} times: {r['argv'][:200]}\n    exit {r['code']} {(r['out'] + r['err'])[:300]!r} {r['files']}")
    print(f"{sum(x.values())} and {sum(y.values())} replies, only on one side: {sum((x - y).values())} and {sum((y - x).values())}")
    return x != y


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[1] == "record":
        sys.exit(record(sys.argv[2], sys.argv[3], sys.argv[4:]))
    if len(sys.argv) > 3 and sys.argv[1] == "compare":
        sys.exit(compare(sys.argv[2], sys.argv[3], int(sys.argv[5]) if sys.argv[4:5] == ["--show"] else 6))
    sys.exit(__doc__)
