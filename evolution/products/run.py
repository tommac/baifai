"""Evolve the OS, web server and database: measure them, judge one change, name the next step.

  run.py                       validate the ledger, measure what the guest can, say what to do next
  run.py --full [--live]       also run each product's checks, benchmarks and public endpoint
  run.py --judge NEED [--note TEXT]   judge the working tree against the admitted revision
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
from statistics import mean
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
LEDGER = HERE / "ledger.json"
OUT = ROOT / "target/baifai/products"
CLI = next((p for p in (ROOT / "target/cli/baifai",) if p.exists()), ROOT / "target/release/baifai")
GUEST = ROOT / "target/baifai/rebuilt.bf"
POLICY = ROOT / "evolution/policies/product_step.bfc"
OPEN_NEEDS = 3          # Close or drop one before adding another.
SOURCES = {"guest", "build", "bench", "live", "record"}
# Where a language proposal has to be recorded before a product may wait for it.
PROPOSALS = ("evolution/ITERATIONS.md", "evolution/OS_ITERATIONS.md", "evolution/os_feedback.json",
             "evolution/web_feedback.json", "evolution/adamant_os_feedback.json", "os/aws/feedback.json",
             "dripstone/feedback.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def environment():
    return dict(os.environ, BAIFAI_COMPILER=str(GUEST))


def guest(name, text, *flags):
    """Compile with the guest, require host agreement and return the executed tests."""
    with tempfile.TemporaryDirectory(dir=OUT) as work:
        source, image = Path(work, f"{name}.bfc"), Path(work, f"{name}.bf")
        source.write_text(text)
        for args in (["self-build", source, image, "--compiler", GUEST, "--cross-check"],
                     ["run", image, "--no-cache", "--max-steps", "10000000", *flags]):
            r = subprocess.run([CLI, *args, "--json"], text=True, capture_output=True, env=environment(), cwd=work)
            report = json.loads(r.stdout)
            failed = [t["name"] for t in report.get("tests", ()) if t["status"] != "passed"]
            require(r.returncode == 0 and not failed, f"{name}: failed {failed or report.get('diagnostics')}")
            if args[0] == "self-build":
                require(report["cross_checked"] and report["compiler_sha256"] ==
                        hashlib.sha256(GUEST.read_bytes()).hexdigest(), f"{name}: not the current guest")
    require(report["tests"], f"{name}: no tests ran")
    return {t["name"]: t for t in report["tests"]}


def decide(*calls):
    """Ask the BAIFAI policy. Python never decides whether a change is admitted."""
    tests = "\n".join(f"test q{i} eff(io.out):(emit {c})" for i, c in enumerate(calls))
    out = guest("decision", POLICY.read_text() + "\n" + tests + "\n", "--allow-io")
    return [out[f"q{i}"]["output"].rstrip("\n") for i in range(len(calls))]


def milli(value):
    return round(value * 1000)


def flag(value):
    return "true" if value else "false"


# ---- measurements ----
def os_guest():
    text = "".join((ROOT / p).read_text() for p in
                   ("os/kernel.bfc", "os/pi3/emitter.bfc", "os/tests.bfc", "evolution/products/os.bfc"))
    tests = guest("os", text)
    return dict(steps_per_job=round((tests["wl_jobs"]["steps"] - tests["wl_none"]["steps"]) / 64, 3))


def os_build():
    made = ROOT / "target/os"
    source = (ROOT / "os/kernel.bfc").read_text() + (ROOT / "os/pi3/emitter.bfc").read_text()
    require((made / "kernel.bfc").read_text() == source, "target/os holds another kernel")
    native = json.loads((made / "translation.json").read_text())
    emulated = json.loads((made / "emulation.json").read_text())
    require(native["image_sha256"] == emulated["image_sha256"] ==
            hashlib.sha256((made / "kernel8.img").read_bytes()).hexdigest(), "stale OS emulation")
    return dict(native_words=native["words"], stack_bytes=native["max_stack_bytes"])


def webserver_guest():
    tests = guest("webserver", (ROOT / "baifaiWbServer/server.bfc").read_text() +
                  (HERE / "webserver.bfc").read_text())
    steps = [t["steps"] for name, t in tests.items() if name.startswith("wl_")]
    require(len(steps) == 7, "webserver workload changed")
    return dict(steps_per_request=round(mean(steps), 3), worst_request_steps=max(steps))


def webserver_live(url="https://baifai.dev/"):
    """Four read-only requests to the site's own public pages."""
    def get(*urls, compressed=True):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["curl", "-sS", "--http1.1", "-m", "20"]
            args += ["-H", "Accept-Encoding: gzip"] if compressed else []
            args += [x for i, u in enumerate(urls) for x in ("-o", f"{tmp}/{i}", u)]
            text = subprocess.run([*args, "-w", "%{http_code} %{num_connects}\n"], text=True,
                                  capture_output=True, check=True).stdout
            rows = [line.split() for line in text.splitlines()]
            require(len(rows) == len(urls) and all(code == "200" for code, _ in rows), "live site failed")
            return [Path(tmp, str(i)).read_bytes() for i in range(len(urls))], sum(int(n) for _, n in rows)
    (sent,), _ = get(url)
    (page,), _ = get(url, compressed=False)
    _, connections = get(url, url)
    return dict(live_page_ratio=round(len(sent) / len(gzip.compress(page, 9)), 3),
                live_requests_per_connection=round(2 / connections, 3))


def database_bench(documents=3000):
    """Estimators that stay steady on a busy machine: the fastest read, and processor time instead of load time."""
    words = "agent branch commit durable memory query record search store vector".split()
    text = lambda i: " ".join(words[(i * k + k) % len(words)] for k in range(1, 26))
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy2(ROOT / "target/dripstone/dripstone", Path(tmp, "dripstone"))
        proc = subprocess.Popen([Path(tmp, "dripstone"), "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                env=dict(os.environ, DRIPSTONE_DIR=str(Path(tmp, "db"))))

        def ask(ops):
            start = time.perf_counter()
            proc.stdin.write(json.dumps(ops).encode() + b"\n")
            proc.stdin.flush()
            reply = json.loads(proc.stdout.readline())
            require("r" in reply, f"database refused: {reply}")
            return time.perf_counter() - start, reply["r"]
        try:
            peak = 0
            for at in range(0, documents, 100):
                ask([["put", f"doc/{i:06}", text(i)] for i in range(at, at + 100)])
                peak = max(peak, int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(proc.pid)], text=True)))
            reads = []
            for i in (n * 7919 % documents for n in range(400)):
                spent, reply = ask([["get", f"doc/{i:06}"]])
                require(reply[0][1] == text(i), "database returned the wrong value")
                reads.append(spent)
        finally:
            proc.stdin.close()
            _, code, used = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(code)
        require(proc.returncode == 0, "database exited with an error")
    return dict(get_us=round(min(reads) * 1e6, 1), user_cpu_ms=round(used.ru_utime * 1000, 1),
                load_memory_mb=round(peak / 1024, 1))


def machine():
    """Timings compare only on the same kind of machine."""
    if sys.platform == "darwin":
        return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    return f"{platform.system()} {platform.machine()}"


MEASURE = {"os": dict(guest=os_guest, build=os_build),
           "webserver": dict(guest=webserver_guest, live=webserver_live),
           "database": dict(bench=database_bench)}


# ---- ledger ----
def validate(ledger):
    require(ledger["schema_version"] == 1 and set(ledger["products"]) == set(MEASURE), "unexpected products")
    entries = sorted((ROOT / "evolution/ledger").glob("*.md"))
    known = "\n".join(p.read_text() for p in [ROOT / p for p in PROPOSALS] + entries if p.exists())
    for key, p in ledger["products"].items():
        for name, m in p["metrics"].items():
            require(m["better"] in ("lower", "higher") and m["from"] in SOURCES
                    and 0 <= m.get("noise_ppm", 0) < 1000000, f"{key}.{name}")
        require(len(p["needs"]) <= OPEN_NEEDS, f"{key}: close or drop a need before adding another")
        ids = [n["id"] for n in p["needs"]] + [n["id"] for n in p["closed"]]
        require(len(ids) == len(set(ids)), f"{key}: duplicate need")
        for n in p["needs"]:
            require(n["metric"] in p["metrics"] and n["harm"] in (1, 2, 3)
                    and all(n[k] for k in ("evidence", "change", "bound_reason")), f"{key}: {n['id']}")
            waits = n.get("waits_on")
            if waits:
                require(set(waits) in ({"language"}, {"person"}), f"{key}: {n['id']} waits_on")
                absent = key == "database" and not present(p)
                if "language" in waits and not absent:
                    require(re.search(rf"(?<![\w.]){re.escape(waits['language'])}(?![\w.])", known),
                            f"{key}: {waits['language']} is not a recorded language proposal")
        for i, g in enumerate(p["generations"], 1):
            require(g["n"] == i and isinstance(g["admitted"], bool) and g["reason"], f"{key}: generation {i}")
    return ledger


def present(product):
    return all((ROOT / f).is_file() for f in product["source"])


def revision(product):
    h = hashlib.sha256()
    for f in product["source"]:
        h.update(f.encode() + b"\0" + hashlib.sha256((ROOT / f).read_bytes()).digest())
    return h.hexdigest()


def admitted(product):
    return next((g for g in reversed(product["generations"]) if g["admitted"]), None)


def meets(product, name, value, bound):
    return value <= bound if product["metrics"][name]["better"] == "lower" else value >= bound


def lower(product, name):
    return flag(product["metrics"][name]["better"] == "lower")


def broken_floors(product, values):
    return [n for n, m in product["metrics"].items()
            if n in values and "floor" in m and not meets(product, n, values[n], m["floor"])]


def run_checks(product):
    arm = ROOT / "target/os-env/bin/python"
    names = {"PYTHON": sys.executable, "ARM_PYTHON": str(arm if arm.exists() else sys.executable)}
    run = lambda command: subprocess.run([names.get(w, w) for w in command], cwd=ROOT, env=environment(),
                                         text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    # Stages run in order. The commands of one stage are independent and run together.
    for stage in product["check"]:
        with ThreadPoolExecutor() as pool:
            failed = [r for r in pool.map(run, stage) if r.returncode]
        for r in failed:
            print(r.stdout[-2000:], file=sys.stderr)
        if failed:
            return False
    return True


def measure(key, sources):
    values = {}
    for source, probe in MEASURE[key].items():
        if source in sources:
            values.update(probe())
    return values


def observe(product, key, values):
    """Keep dated values for what a normal build cannot measure again."""
    for name, value in values.items():
        if product["metrics"][name]["from"] in ("bench", "live"):
            product["observed"][name] = dict(value=value, date=date.today().isoformat())


def status(key, product, values):
    known = {n: o["value"] for n, o in product["observed"].items()} | values
    needs = []
    for n in product["needs"]:
        require(n["metric"] in known, f"{key}: {n['metric']} was never measured, run --full or --live")
        needs.append(dict(n, value=known[n["metric"]], met=meets(product, n["metric"], known[n["metric"]], n["bound"])))
    unmet = [n for n in needs if not n["met"]]
    last, now = admitted(product), revision(product)
    judged = bool(last) and last["source_sha256"] == now
    broken = broken_floors(product, known)
    calls = [f"(i64_to_str (@rank {n['harm']} (@gap_ppm {milli(n['value'])} {milli(n['bound'])} "
             f"{lower(product, n['metric'])})))" for n in unmet]
    ready = sum("waits_on" not in n for n in unmet)
    *ranks, step = decide(*calls, f"(@next_step {len(broken)} {flag(not judged)} {ready} {len(unmet) - ready})")
    for n, r in zip(unmet, ranks):
        n["rank"] = int(r)
    unmet.sort(key=lambda n: -n["rank"])
    return dict(step=step, revision=now, generation=last and last["n"], values=known, broken_floors=broken,
                needs=unmet, met=[n["id"] for n in needs if n["met"]])


def judge(key, product, need_id, note, live):
    need = next((n for n in product["needs"] if n["id"] == need_id), None)
    before, now = admitted(product), revision(product)
    require(need or before is None, f"{key} has no open need {need_id}")
    remote = need and product["metrics"][need["metric"]]["from"] == "live"
    require(remote or all(g["source_sha256"] != now for g in product["generations"]), "this revision was already judged")
    passed = run_checks(product)
    values = measure(key, {"guest", "build", "bench"} | ({"live"} if live or remote else set())) if passed else {}
    entry = dict(n=len(product["generations"]) + 1, date=date.today().isoformat(), source_sha256=now, need=need_id,
                 metrics=values, machine=machine(), note=note)
    if before is None:
        require(passed and not broken_floors(product, values), "the first revision must pass its checks and floors")
        entry.update(need=None, admitted=True, reason="baseline")
    else:
        # Compare the same things only. A dated observation stands in when an older entry lacks one.
        old = {n: o["value"] for n, o in product["observed"].items()} | before["metrics"]
        noise = {n: m.get("noise_ppm", 0) for n, m in product["metrics"].items()}
        shared = [n for n in values if n in old and
                  (product["metrics"][n]["from"] != "bench" or before.get("machine") == entry["machine"])]
        gains = dict(zip(shared, map(int, decide(*[
            f"(i64_to_str (@gain_ppm {milli(old[n])} {milli(values[n])} {lower(product, n)}))" for n in shared])))) if shared else {}
        worse = [n for n in shared if n != need["metric"] and gains[n] < -noise[n]]
        met = need["metric"] in values and meets(product, need["metric"], values[need["metric"]], need["bound"])
        verdict, = decide(f"(let ((v (@judge {flag(passed)} {len(broken_floors(product, values))} {len(worse)} "
                          f"{flag(met)} {gains.get(need['metric'], 0)} {noise[need['metric']]}))) "
                          f"(str_concat (if (.0 v) \"admit \" \"reject \") (.1 v)))")
        word, reason = verdict.split()
        entry.update(admitted=word == "admit", reason=reason, gains_ppm=gains, worse=worse)
        if entry["admitted"] and met:
            product["needs"].remove(need)
            product["closed"].append(dict(id=need["id"], generation=entry["n"]))
    if entry["admitted"]:
        observe(product, key, values)
    product["generations"].append(entry)
    return entry


def save(changed, before):
    """Replace only the measured products. Another session may be recording a different one."""
    with open(OUT / "ledger.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        ledger = json.loads(LEDGER.read_text())
        for key, product in changed.items():
            require(ledger["products"][key] == before[key], f"{key} changed in the ledger while measuring, run again")
            ledger["products"][key] = product
        staged = LEDGER.with_suffix(".tmp")
        staged.write_text(json.dumps(validate(ledger), indent=2) + "\n")
        staged.replace(LEDGER)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("product", nargs="*", help="os, webserver or database (default all)")
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--judge", metavar="NEED", help="an open need, or 'baseline' for a product's first entry")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ledger = validate(json.loads(LEDGER.read_text()))
    chosen = args.product or list(ledger["products"])
    require(set(chosen) <= set(MEASURE), "unknown product")
    before = json.loads(LEDGER.read_text())["products"]
    require(not args.judge or len(chosen) == 1, "judge one product at a time")

    def work(key):
        product = ledger["products"][key]
        if not present(product):
            return dict(step="absent", missing=[f for f in product["source"] if not (ROOT / f).is_file()])
        if args.judge:
            entry = judge(key, product, args.judge, args.note, args.live)
            print(json.dumps(entry))
            values = entry["metrics"] or measure(key, {"guest"})
        else:
            if args.full:
                require(run_checks(product), f"{key}: checks failed")
            values = measure(key, {"guest"} | ({"build", "bench"} if args.full else set())
                             | ({"live"} if args.live else set()))
            observe(product, key, values)
        return status(key, product, values)
    with ThreadPoolExecutor() as pool:
        report = dict(zip(chosen, pool.map(work, chosen)))
    if args.judge or args.full or args.live:
        save({key: ledger["products"][key] for key in chosen}, before)
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    for key, r in report.items():
        if r["step"] == "absent":
            print(f"{key}: not in this checkout ({', '.join(r['missing'])})")
            continue
        print(f"{key}: {r['step']}" + (f", floors broken: {', '.join(r['broken_floors'])}" if r["broken_floors"] else ""))
        for n in r["needs"]:
            waits = n.get("waits_on", {})
            print(f"  {n['id']}: {n['metric']} {n['value']:g}, needs {n['bound']:g}"
                  + "".join(f", waits on {k} {v}" for k, v in waits.items()))
    demand = sorted({(n["waits_on"]["language"], key) for key, r in report.items() for n in r.get("needs", ())
                     if "language" in n.get("waits_on", {})})
    if demand:
        print("language proposals a product is waiting for: " + ", ".join(f"{n} ({k})" for n, k in demand))
    if any(r.get("broken_floors") for r in report.values()):
        sys.exit("a product fell below a floor")


if __name__ == "__main__":
    main()
