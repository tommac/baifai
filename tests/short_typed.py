"""Check the typed short form with only a copy of the guest command."""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def require(ok, evidence):
    if not ok:
        raise AssertionError(f"typed short form: {str(evidence)[:1000]}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(command):
    with tempfile.TemporaryDirectory(prefix="typed-") as td:
        place = Path(td)
        exe = place / "baifai"
        shutil.copy(command, exe)
        name = "é example.b"
        source, image = place / name, place / "out.bf"
        env = {"HOME": td, "PATH": "", "LC_ALL": "C"}

        def run(*args, code=0, write=False):
            before = source.read_bytes()
            old = image.read_bytes() if image.exists() else None
            result = subprocess.run([exe, *args], cwd=td, stdin=subprocess.DEVNULL, env=env,
                                    capture_output=True, timeout=20)
            require(result.returncode == code and not result.stderr, result)
            wanted = {exe, source}
            if write or old is not None:
                wanted.add(image)
            require(set(place.iterdir()) == wanted and source.read_bytes() == before, args)
            if old is not None:
                require(image.read_bytes() == old, "overwrote existing artifact")
            return result.stdout.decode()

        def reply(*args, code=0, write=False, repair=False):
            r = json.loads(run(*args, "--json", code=code, write=write))
            require(r["mode"] == "typed" and r["success"] is (code == 0), r)
            require(type(r["schema_version"]) is int and r["schema_version"] == 1, r)
            require(r["status"] == ("complete", "failed", "usage", "limit")[code], r)
            require(r["source_sha256"] == digest(source.read_bytes()) or
                    (code == 2 and r["source_sha256"] == ""), r)
            require(isinstance(r["output"], str) and isinstance(r["generated"], list)
                    and all(isinstance(x, str) for x in r["generated"]), r)
            require("No proof" in r["proof_scope"] and "total_proven" not in r, r)
            require(isinstance(r["diagnostics"], list) and bool(r["diagnostics"]) == bool(code), r)
            for d in r["diagnostics"]:
                require(all(isinstance(d[k], str) and d[k] for k in ("code", "message", "next_step")), d)
                require(d["line"] is None or type(d["line"]) is int and d["line"] > 0, d)
            if code:
                require(not r["generated"] and r["artifact_sha256"] == "", r)
                require(r["next_action"] == "review_diagnostics", r)
                require("continuation" not in r and "commit" not in r, r)
            else:
                require(re.fullmatch("[0-9a-f]{64}", r["artifact_sha256"]), r)
            if not repair:
                require(r["repairs"] == [], r)
            return r

        def stages(r, lower, written, count, exploration):
            require(r["lowering"] == {"status": lower}, r)
            require(r["written"] == {"status": written, "assertions": count}, r)
            require(type(r["written"]["assertions"]) is type(count), r)
            require(r["exploration"] == {"status": exploration}, r)

        square = "sq(x) = x*x\n"
        source.write_text(square + 'answer() = 42\n')
        examples = reply("check", name)
        stages(examples, "complete", "absent", 0, "complete")
        require(examples["next_action"] == "add_assertion", examples)
        generated = "\n".join(examples["generated"])
        calls = re.findall(r"^sq\((-?\d+)\) = (-?\d+)$", generated, re.M)
        require(calls and all(int(v) == int(n) ** 2 for n, v in calls), examples)
        require("answer() = 42" in generated and "tests pass" not in examples["output"], examples)
        plain = run("check", name)
        require("answer() = 42" in plain and "sq(" in plain, plain)
        source.write_text(square + 'show "1 of 1 tests pass"\n')
        spoof = reply("check", name)
        require("1 of 1 tests pass" in spoof["output"], spoof)
        stages(spoof, "complete", "absent", 0, "complete")
        # Replay one generated input against an independent arithmetic oracle.
        x = int(calls[0][0])
        source.write_text(square + f"? sq({x}) == {x * x}\n")
        require("1 of 1 tests pass" in reply("check", name)["output"], x)
        source.write_text(square + f"? sq({x}) == {x * x + 1}\n")
        require(reply("check", name, code=1)["diagnostics"][0]["line"] == 2, x)

        source.write_text(square + '? sq(2) == 4\nshow "line 99: is false"\n')
        passed = reply("run", name, "--typed")
        stages(passed, "complete", "passed", 1, "complete")
        require(passed["next_action"] == "inspect_observations", passed)
        require("1 of 1 tests pass" in passed["output"] and "line 99: is false" in passed["output"], passed)
        built = reply("compile", name, image.name, write=True)
        stages(built, "complete", "passed", 1, "skipped")
        require(built["next_action"] == "verify_artifact", built)
        require(not built["generated"] and built["output"] == passed["output"], built)
        require(digest(image.read_bytes()) == built["artifact_sha256"] == passed["artifact_sha256"], built)
        ran = json.loads(run("run", image.name, "--json"))
        require(ran["success"] and [t["status"] for t in ran["tests"]] == ["passed"], ran)
        reply("compile", name, image.name, code=2)
        reply("compile", name, "missing/parent.bf", code=2)
        reply("compile", name, "invalid\nname.bf", code=2)
        reply(name, "--typed", "--typo", code=2)
        reply("check", name, "--json", code=2)
        reply("run", name, "--allow-io", code=2)
        for flag in ("--resume", "--require-policy"):
            stages(reply("check", name, flag, "stale", code=2), "not_run", "not_run", None, "not_run")

        source.write_text(square + "? sq(2) == 3\n? sq(3) == 8\n")
        failed = reply(name, code=1)
        stages(failed, "complete", "failed", 2, "not_run")
        require(all(t in failed["output"] for t in ("line 2:", "line 3:", "0 of 2 tests pass")), failed)
        require([d["message"] for d in failed["diagnostics"]] == failed["output"].splitlines()[:2], failed)
        require([d["line"] for d in failed["diagnostics"]] == [2, 3], failed)
        stages(reply("compile", name, "refused.bf", code=1), "complete", "failed", 2, "not_run")
        source.write_text("show 1 + [2]\n")
        require(reply(name, "--typed", code=1)["diagnostics"][0]["line"] == 1, name)

        # Locate the conflicting values in a nested literal without accepting a mixed map.
        source.write_text('rows() = [{"id":"a","name":"Ada","rating":5}]\nshow rows()\n')
        mixed = reply("compile", name, "mixed.bf", code=1)
        stages(mixed, "failed", "not_run", None, "not_run")
        require(mixed["diagnostics"][0]["message"] ==
                "line 1: int and text differ (map values at 'id' and 'rating' need one type)", mixed)
        source.write_text('row() = {"e.id":1, "e.name":"Ada"}\nshow row()\n')
        reverse = reply("check", name, code=1)
        require(reverse["diagnostics"][0]["message"] ==
                "line 1: text and int differ (map values at 'e.id' and 'e.name' need one type)", reverse)
        for original in ('bad() = "x" + 1\nshow bad()\n',
                         'bad() = {"key":1,"key":"x"}\nshow bad()\n',
                         'bad(k) = {k:1,"name":"x"}\nshow bad("count")\n',
                         'bad() = {"line\\nbreak":1,"name":"x"}\nshow bad()\n',
                         'bad() = {"' + 'k' * 33 + '":1,"name":"x"}\nshow bad()\n'):
            source.write_text(original)
            other = reply("check", name, code=1)
            require(other["diagnostics"][0]["message"] == "line 1: text and int differ", other)
        source.write_text('row() = {"e.id":1,"e.count":2}\n? row()["e.count"] == 2\n')
        stages(reply("check", name), "complete", "passed", 1, "complete")
        tagged = ('one Value = Text s | Number n\n'
                  'row() = {"name":Text("Ada"), "score":Number(1)}\n')
        source.write_text(tagged + '? row()["name"] == Text("Ada")\n? row()["score"] == Number(1)\n')
        stages(reply("check", name), "complete", "passed", 2, "complete")
        source.write_text(tagged + '? row()["name"] == Number(1)\n')
        stages(reply("compile", name, "wrong-tag.bf", code=1), "complete", "failed", 1, "not_run")

        source.write_text(square + "show sq(2\n")
        broken = reply("check", name, code=1, repair=True)
        stages(broken, "failed", "not_run", None, "not_run")
        fix, = broken["repairs"]
        candidate = square + "show sq(2)\n"
        require(fix["source_sha256"] == broken["source_sha256"] and fix["change"]
                and fix["candidate"] == candidate and fix["candidate_sha256"] == digest(candidate.encode()), fix)
        source.write_text(candidate)
        require(reply(name)["output"].strip() == "4", candidate)
        source.write_text(square + "? sq(2) == 3\nshow sq(2\n")
        reply("check", name, code=1)
        source.write_text(square + "show sq(1 + 1\n")
        reply("check", name, code=1)
        source.write_text("bad(x) = bad(x)\nshow bad(1)\n")
        stopped = reply("compile", name, "stop.bf", code=3)
        stages(stopped, "complete", "limit", 0, "not_run")
        require(stopped["diagnostics"][0]["code"] == "E_RESOURCE" and stopped["diagnostics"][0]["line"] is None, stopped)
        source.write_text("bad(x) = bad(x)\n? bad(1) == 1\n")
        stages(reply("check", name, code=3), "complete", "limit", 1, "not_run")
        source.write_text("bad(x) = bad(x)\n")
        stages(reply("check", name, code=3), "complete", "absent", 0, "limit")
        source.write_text("bad(x) = 1 if x == 1 else bad(x)\n? bad(1) == 1\n")
        partial = reply("check", name, code=3)
        stages(partial, "complete", "passed", 1, "limit")
        require("1 of 1 tests pass" in partial["output"] and partial["diagnostics"][0]["code"] == "E_RESOURCE", partial)
        env["BAIFAI_MAX_MEMORY"] = "oops"
        stages(reply("check", name, code=2), "not_run", "not_run", None, "not_run")
        # A fatal heap limit does not report a trusted source digest or any completed stage.
        env["BAIFAI_MAX_MEMORY"] = "1"
        crash = json.loads(run("compile", name, "oom.bf", "--json", code=3))
        stages(crash, "unknown", "unknown", None, "unknown")
        require(crash["source_sha256"] == crash["artifact_sha256"] == "" and not crash["success"]
                and crash["status"] == "limit" and crash["next_action"] == "review_diagnostics", crash)


if __name__ == "__main__":
    check(sys.argv[1])
