#!/usr/bin/env python3
"""What agents got wrong once: every version of a program that a check refused in the trial of bench/replies, and what the commands say to it today.

    python3 -B tests/refusals.py FREE RUST [--record] [--only TEXT] [--shard 1/3] [--jobs N]

Each version is built again by both commands. They must give the same verdict, the one in tests/refusals.txt: `refused CODE`; `repaired ID`, when the
repairs that the reply proposes, each with one candidate, give a program that the strict gate accepts; `repaired, then CODE`; or `accepted ID`. RUST no
longer changes and proves less. Where that alone makes a difference, both verdicts stand in the file, `OURS | ITS`, and its own can only be that it found no
proof. If it knows an input that breaks the program, the two disagree and the run fails. So a wrong program can't pass one day because a rule was lost, and a repair can't start to give another program. A test harness, not part of the product.
"""
import argparse, collections, concurrent.futures as cf, functools, glob, hashlib, json, os, pathlib, re, subprocess, sys, tempfile, threading, time

ROOT = pathlib.Path(__file__).resolve().parent.parent
RUNS, KNOWN = ROOT / "bench/replies/runs/held", ROOT / "tests/refusals.txt"
CHECKS = ("build-total", "assemble", "check", "verify", "run", "self-build", "test")
HUNK = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\n")
UNPROVEN = re.compile(r"(refused|repaired, then) E_TOTAL_UNPROVEN(_EFFECT_FN)?")
SECONDS = 1200  # of processor time for one build, only so that none runs for ever: a verdict must not depend on how fast a computer is


def changed(old, diff):
    """`old` with a change as difflib writes it, without context lines. A last line without a line break runs into the next one, so lengths decide."""
    lines, out, done, at = old.splitlines(True), [], 0, 0
    hunk = HUNK.search(diff)
    while hunk:
        start, less, more = int(hunk[1]), int(hunk[2] or 1), int(hunk[4] or 1)
        keep = start - 1 if less else start
        out += lines[done:keep]; done, at = keep, hunk.end()
        for _ in range(less):
            if diff[at:at + 1 + len(lines[done])] != "-" + lines[done]: raise ValueError("the stored change does not fit")
            at += 1 + len(lines[done]); done += 1
        for _ in range(more):
            end = diff.find("\n", at) + 1 or len(diff); out.append(diff[at + 1:end]); at = end
        hunk = HUNK.match(diff, at)
    if at != len(diff): raise ValueError("the stored change does not fit")
    return "".join(out + lines[done:])


def versions(shard="1/1"):
    """name: text, for each version that a check refused before the gate first accepted the task's file; stripe versions after replay so one long run can span shards"""
    (part, parts), out = map(int, shard.split("/")), {}
    if not 1 <= part <= parts: sys.exit(f"no such shard: {shard}")
    for path in sorted(glob.glob(f"{RUNS}/*.json")):
        run = json.loads(pathlib.Path(path).read_text()); text, version, refused = "", 0, set()
        for call in run["calls"]:
            if "file" in call: text = changed(text, call["file"]); version += 1
            if not version or call["argv"][:1] == [] or call["argv"][0] not in CHECKS: continue
            if call["exit"] == "0":
                if call["argv"][0] == "build-total" and any(a.endswith(run["task"].split(".")[1] + ".bfc") for a in call["argv"]): break
            elif version not in refused: refused.add(version); out[f"{pathlib.Path(path).stem}-{len(refused):02}"] = text
    return dict(list(out.items())[part - 1::parts])


BUILT, LOCK = {}, threading.Lock()  # (command, text): its result, and how long it took


def build(command, text, place):
    """One build of each text: agents often send exactly what the reply before had proposed."""
    with LOCK:
        mine = (command, text) not in BUILT
        if mine: BUILT[command, text] = cf.Future()
        result = BUILT[command, text]
    if mine:
        start = time.time()
        try: result.set_result((really(command, text, place), time.time() - start))
        except BaseException as e: result.set_exception(e)
    return result.result()[0]


@functools.lru_cache(None)
def whole(command): return ["--full"] * (b"--full" in subprocess.run([command, "build-total", "--help"], capture_output=True).stdout)  # all repairs, not the first ones


def really(command, text, place):
    source, module = place / "a.bfc", place / "a.bf"; source.write_text(text, newline="") if sys.version_info >= (3, 10) else source.write_bytes(text.encode())
    done = subprocess.run(["/bin/sh", "-c", f'ulimit -t {SECONDS}; exec "$@"', "sh", command, "build-total", source, module, "--json", *whole(command)], stdin=subprocess.DEVNULL, capture_output=True, text=True, cwd=place)
    if done.returncode not in (0, 1): return ("ended with", str(done.returncode)), []
    reply = json.loads(done.stdout); found = reply.get("diagnostics") or []
    if done.returncode == 0: return ("accepted", reply["program_id"]), []
    repairs = (found[0].get("details") or {}).get("repairs") or []
    return ("refused", found[0]["code"]), [r for r in repairs if isinstance(r, dict)]  # for a missing proof they are advice in words


def verdict(command, text):
    with tempfile.TemporaryDirectory() as place:
        place = pathlib.Path(place); (word, what), repairs = build(command, text, place)
        if not repairs or any(len(r["candidates"]) != 1 for r in repairs): return f"{word} {what}"
        data = text.encode()
        for c in sorted((r["candidates"][0] for r in repairs), key=lambda c: -c["byte"]):
            cut = c["delete"].encode()
            if data[c["byte"]:][:len(cut)] != cut or c["source_sha256"] != hashlib.sha256(text.encode()).hexdigest(): return "a repair that does not fit"
            data = data[:c["byte"]] + data[c["byte"] + len(cut):]
        (word, what), _ = build(command, data.decode(), place)
        return f"repaired {what}" if word == "accepted" else f"repaired, then {what}" if word == "refused" else f"repaired, then {word} {what}"


def main():
    p = argparse.ArgumentParser(); p.add_argument("commands", nargs="+"); p.add_argument("--record", action="store_true"); p.add_argument("--only", default=""); p.add_argument("--shard", default="1/1"); p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args(); commands = [os.path.abspath(c) for c in a.commands]; os.environ.setdefault("BAIFAI_COMPILER", str(ROOT / "target/baifai/rebuilt.bf")); os.environ["PATH"] = "/usr/bin:/bin"
    texts = {n: t for n, t in versions(a.shard).items() if a.only in n}; whole = not a.only and a.shard == "1/1"; known = dict(l.split(" ", 1) for l in KNOWN.read_text().splitlines()) if KNOWN.exists() else {}
    with cf.ThreadPoolExecutor(a.jobs) as pool: said = list(pool.map(lambda x: verdict(x[1], texts[x[0]]), [(n, c) for n in texts for c in commands]))
    bad, now = [], {}
    for i, name in enumerate(texts):
        each = said[i * len(commands):(i + 1) * len(commands)]; now[name] = each[0] if len(set(each)) == 1 else " | ".join(each)
        if len(set(each)) > 1 and not all(UNPROVEN.fullmatch(x) for x in each[1:] if x != each[0]): bad.append(f"{name}: the commands disagree: {' | '.join(each)}")
        elif "ended with" in each[0]: bad.append(f"{name}: {each[0]}")
        elif not a.record and known.get(name) != now[name]: bad.append(f"{name}: {now[name]}, but recorded: {known.get(name)}")
    if whole and not a.record: bad += [f"{name}: recorded, but no such version" for name in known.keys() - now.keys()]
    if a.record and whole: KNOWN.write_text("".join(f"{n} {v}\n" for n, v in now.items()))
    print(len(texts), "refused versions:", ", ".join(f"{n} {w}" for w, n in collections.Counter(re.sub(r" [0-9a-f]{64}$", "", v) for v in now.values()).most_common()))
    slow = sorted(((f.result()[1], os.path.basename(c), t) for (c, t), f in BUILT.items()), reverse=True); name_of = {t: n for n, t in texts.items()}
    print(f"{len(slow)} builds, {round(sum(s for s, _, _ in slow))} s; the slowest:", ", ".join(f"{round(s)} s {c} {name_of.get(t, 'a repaired one')}" for s, c, t in slow[:6]))
    for line in bad[:40]: print("  ", line)
    if bad or not texts: sys.exit(f"{len(bad)} differ")


if __name__ == "__main__": main()
