"""Stack use, logical limits and precise failure controls for the guest interpreter."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def invoke(*args, fail=False, memory=None):
    env = dict(os.environ)
    if memory is not None:
        env["BAIFAI_MAX_MEMORY"] = str(min(memory, int(env.get("BAIFAI_MAX_MEMORY", memory))))
    cmd = [sys.argv[1], *map(str, args), "--full", "--json"]
    p = subprocess.run(cmd, env=env, text=True, capture_output=True, timeout=90)
    require(p.returncode == int(fail), (cmd, p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


def compile_fixture(name, root):
    image = root / f"{name}.bf"
    built = invoke("assemble", Path(__file__).with_name(name + ".bfc"), image)
    require(built["success"] and built["guest"]["cross_checked"], built)
    return image, built["guest"]


def run(image, *opts, **kwargs):
    report = invoke("run", image, *opts, **kwargs)
    return {r["name"]: r for r in report["tests"]}


def check_deep(root):
    image, _ = compile_fixture("tail_deep", root)
    tests = run(image, "--max-steps", 4_000_020, "--max-depth", 500_004, memory=32)
    # Independent counts include the call, its forwarding jumps, copies and return.
    require({name: (t["status"], t["steps"], t["contract_steps"]) for name, t in tests.items()} == {
        "deep": ("passed", 3_500_009, 500_001),
        "mutual": ("passed", 4_000_020, 500_004),
        "below": ("passed", 5, 499_995),
        "edge": ("passed", 5, 500_003),
        "over": ("passed", 5, 500_011),
    }, tests)
    capped = run(image, fail=True)["deep"]
    d = capped["diagnostic"]
    require(capped["steps"] == 3997 and d["alias"] == "down" and d["code"] == "E_RESOURCE"
            and d["details"] == {"limit": 1000, "resource": "call_depth"}, d["message"])

    # A tail chain reached from a contract spends contract ticks, including
    # its delayed returns. The 500,001st tick can be in either function.
    limited = run(image, "--max-steps", 10, "--max-depth", 62_504, fail=True)
    require(limited["below"] == tests["below"], limited["below"])
    for name, alias, region, args in [
        ("edge", "guard", "pre", [[], [62499]]),
        ("over", "down", "body", [[], [62500], [62500], [62499], [62498]]),
    ]:
        row = limited[name]
        d = row["diagnostic"]
        require((row["steps"], row["contract_steps"]) == (1, 500_001)
                and d["details"] == {"limit": 500000, "resource": "contract_steps"}
                and (d["code"], d["alias"], d["coord"]["region"], d["coord"]["op"])
                == ("E_RESOURCE", alias, region, "ret")
                and [frame["args"] for frame in d["witness"]["call_stack"]] == args, row)


def check_contract(root):
    source, image = root / "carry.bfc", root / "carry.bf"
    call = "(@carry (- $0 1) $1)"
    program = f"""!bf2 tail_result
fn carry(I I)->I ~ $0 ? (>= $0 0) ! (== $ret $1):(if (<= $0 0) $1 {call})
test result:(assert (== (@carry 50 -9223372036854775808) -9223372036854775808))
"""
    source.write_text(program)
    report = invoke("build-total", source, image)
    require(report["total_proven"] and report["proof_scope"]["artifact_sha256"]
            == hashlib.sha256(image.read_bytes()).hexdigest(), report)
    for opts, cost in [([], 255), (["--trust-verified-contracts"], 53)]:
        row = run(image, *opts)["result"]
        require((row["status"], row["steps"], row["contract_steps"]) == ("passed", 359, cost), row)

    # Change the argument in transit, preserving the operator's postcondition.
    source.write_text(program.replace(call, "(@carry (- $0 1) (w+ $1 1))"))
    err = invoke("build-total", source, image, fail=True)["diagnostics"][0]
    require(err["code"] == "E_COUNTEREXAMPLE" and err["details"]["underlying_code"] == "E_POSTCONDITION", err)
    invoke("assemble", source, image)
    row = run(image, "--trust-verified-contracts", fail=True)["result"]
    require(row["diagnostic"]["code"] == "E_POSTCONDITION", row)


def boundaries(image, guest, names):
    """One immutable, acknowledged artifact. Each execution has a fresh budget."""
    pin = guest["sha256"]
    require(hashlib.sha256(image.read_bytes()).hexdigest() == pin, guest)
    with subprocess.Popen([sys.argv[1], "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as proc:
        timer = threading.Timer(90, proc.kill)
        timer.start()
        try:
            def request(i, method, **params):
                print(json.dumps(dict(id=i, method=method, params=dict(full=True, **params))),
                      file=proc.stdin, flush=True)
                reply = json.loads(proc.stdout.readline())
                require(reply["id"] == i and reply["ok"] is True and not reply.get("omitted"), reply)
                result = reply["result"]
                require(not result.get("omitted"), reply)
                return result

            loaded = request(0, "load", path=str(image), require_artifact=pin)
            require(loaded["program_id"] == guest["program_id"] and loaded["workspace"] == "main"
                    and loaded["total_proven"] is False and loaded["holes"] == [], loaded)
            small = []
            for n in range(1, 58):
                result = request(n, "run", max_steps=n)
                rows = result["tests"]
                require(result["success"] is False and len(rows) == len(names)
                        and {t["name"] for t in rows} == names, result)
                small.append(next(t for t in rows if t["name"] == "small"))
            proc.stdin.close()
            require(proc.stdout.read() == "" and proc.wait() == 0, "unexpected end of serve")
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
    require(hashlib.sha256(image.read_bytes()).hexdigest() == pin, "changed VM fixture")
    return small


def stale_controls(image, guest):
    """Intentionally continue after refused loads to detect stale execution."""
    pin = guest["sha256"]
    wrong = "0" * 64
    bad = image.with_suffix(".corrupt")
    bad.write_bytes(b"invalid")
    load = dict(path=str(image), require_artifact=pin)
    requests = [("load", load), ("fork", {"to": "safe"}), ("run", {"require_artifact": wrong}),
                ("call_export", {"require_artifact": wrong}), ("load", dict(load, require_artifact=wrong)),
                ("run", {}), ("inspect", {}), ("run", {"workspace": "safe", "require_artifact": pin}),
                ("load", load), ("run", {}), ("load", {"path": str(bad)}), ("verify", {}),
                ("fork", {"to": "stale"}), ("call_export", {}), ("eval_candidates", {})]
    data = "".join(json.dumps(dict(id=i, method=m, params=dict(full=True, **p))) + "\n"
                   for i, (m, p) in enumerate(requests))
    result = subprocess.run([sys.argv[1], "serve"], input=data, text=True, capture_output=True,
                            timeout=90, check=True)
    rows = [json.loads(line) for line in result.stdout.splitlines()]
    require(not result.stderr and [r["id"] for r in rows] == list(range(len(requests))), result.stderr)
    for i, r in enumerate(rows):
        if i in (0, 1, 6, 7, 8, 9):
            require(r["ok"] is True and not r.get("omitted"), r)
        elif i == 10:
            require(r["ok"] is False and r["error"]["diagnostics"] and "result" not in r, r)
        else:
            require(r["ok"] is False and r["error"]["code"] == "E_STALE" and "result" not in r, r)
    require(rows[6]["result"]["program_id"] == guest["program_id"], "lost original workspace")
    require(rows[7]["result"] == rows[9]["result"] and rows[9]["result"]["success"] is False,
            "reloaded and independent workspaces differ")


def check_controls(root):
    image, guest = compile_fixture("tail_vm", root)
    stale_controls(image, guest)
    tests = run(image, "--allow-io", fail=True)
    expected = {
        "decrease": ("E_DEC_NOT_DECREASING", "zag", 4, 2),
        "negative": ("E_DEC_NEGATIVE", "neg", 5, 2),
        "nested_failure": ("E_DIV_ZERO", "nested", 36, 9),
        "output": ("E_DIV_ZERO", "noisy", 24, 5),
        "post": ("E_POSTCONDITION", "q", 39, 23),
        "pre": ("E_PRECONDITION", "p", 13, 11),
        "trap": ("E_DIV_ZERO", "after", 29, 5),
    }
    for name, want in expected.items():
        row = tests[name]
        d = row["diagnostic"]
        got = (d["code"], d["alias"], row["steps"], row["contract_steps"])
        require(row["status"] == "failed" and got == want, row)
    for name in ("small", "clocked", "column"):
        require(tests[name]["status"] == "passed", tests[name])
    require(tests["output"]["output"] == "4\n3\n2\n1\n", tests["output"])
    require(run(image, fail=True)["output"]["diagnostic"]["code"] == "E_CAPABILITY", "ungranted output")
    post = tests["post"]["diagnostic"]["witness"]["call_stack"]
    require([frame["args"] for frame in post] == [[], [6], [5], [4], [3]], post)
    mixed = tests["nested_failure"]["diagnostic"]["witness"]["call_stack"]
    require([frame["alias"] for frame in mixed] == ["nested_failure"] + ["nested", "mixed"] * 4 + ["nested"], mixed)

    # Tracing retains frames and steps through every return. The compressed
    # run must give the same state even on exhaustion inside a delayed copy.
    traced = invoke("trace", image, "small")
    trace = traced.pop("trace")
    require(traced == tests["small"] and (traced["steps"], traced["contract_steps"]) == (57, 8), traced)
    require(trace["node_steps"] == {"a": 27, "b": 22, "outer": 2, "small": 4, "wrapped": 2}, trace)
    events = [e for e in trace["events"] if e["event"] in ("call", "return")]
    require([e["depth"] for e in events] == [*range(1, 9), *range(8, 0, -1)], events)
    require(all(e.get("value") == 12 for e in events[8:]), events)
    for n, small in enumerate(boundaries(image, guest, tests.keys()), 1):
        opts = ["--max-steps", n]
        recorded = invoke("trace", image, "small", *opts, fail=n < 57)
        recorded.pop("trace")
        require(recorded == small, (n, recorded, small))
        if n < 57:
            d = small["diagnostic"]
            require(d["code"] == "E_RESOURCE" and d["details"] == {"resource": "steps", "limit": n}
                    and small["steps"] == n + 1, small)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check_deep(Path(folder))
        check_contract(Path(folder))
        check_controls(Path(folder))
    print("Guest VM tail calls passed deep recursion, contract and effect controls, and 57 step boundaries")
