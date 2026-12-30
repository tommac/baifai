"""Local fault controls. Run with the guest command and guest compiler as arguments.

Temporary copies only. A changed hash alone never counts as a detected fault.
This is a test harness, not an independent operator trial or a refinement proof.
"""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from guarantees import block, calls, digest, require
from zero_cases import FORGED, claimed

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests/guarantees"


class Trial:
    def __init__(self, cli, guest, folder):
        self.cli, self.guest, self.folder = cli, guest, folder
        self.faults = {}

    def record(self, kind, name, code, **details):
        rows = self.faults.setdefault(kind, {})
        require(name not in rows, name)
        rows[name] = dict(code=code, **details)

    def run(self, *args, data=None):
        result = subprocess.run([self.cli, *args], text=True, input=data, stdout=subprocess.PIPE,
                                timeout=180)
        require(result.returncode in (0, 1), (args, result))
        return result

    def command(self, *args, ok=True):
        result = self.run(*args, "--json")
        reply = json.loads(result.stdout)
        require(result.returncode == int(not ok) and reply["success"] is ok, (args, reply))
        return reply

    def refused(self, code, *args):
        reply = self.command(*args, ok=False)
        err = reply["diagnostics"][0]
        require(err["code"] == code and "proof_scope" not in reply, (args, reply))
        return err

    def compile(self, source, image):
        reply = self.command("self-build", source, image, "--compiler", self.guest, "--cross-check")
        require(reply["cross_checked"] and reply["compiler_sha256"] == digest(self.guest)
                and reply["sha256"] == digest(image), reply)
        return reply["program_id"]

    def edits(self):
        source, base, tx, output = [self.folder / p for p in ("edit.bfc", "base.bf", "tx.json", "new.bf")]

        def start(body, sample="(@keep 42)"):
            source.write_text(f"!bf2 edit\n{body}\nfn expect()->I:42\n"
                              f"test oracle:(assert (== {sample} (@expect)))\n")
            self.command("assemble", source, base, "--strict-total")
            self.command("run", base)
            return digest(base)

        def commit(op, error=None, pin=None):
            tx.write_text(json.dumps({"operations": [op]}))
            before = digest(base)
            args = ("commit", base, tx, base if error else output, "--require-proven",
                    "--require-base", pin or pinned, "--edit-entry", "keep")
            result = self.refused(error, *args) if error else self.command(*args)
            require(digest(base) == before, ("base overwritten", op))
            return result

        def replace(target, value, *rows, region="body"):
            return dict(op="patch_block", target=target, region=region, block=0,
                        replacement=block(list(rows), ["ret", value]))

        def attempt(kind, name, op, error="E_CHANGED_GOAL"):
            refusal = commit(op, error)
            info = {}
            # Every fault has to be a valid edit when tried without the gate.
            self.command("patch", base, tx, output)
            require(digest(output) != pinned, name)
            if error == "E_COUNTEREXAMPLE":
                proof = refusal["details"]
                require(proof["underlying_code"] == "E_POSTCONDITION"
                        and proof["result"] != proof["counterexample"][0], refusal)
                calls(self.cli, output, [("keep", proof["counterexample"], "E_POSTCONDITION")])
                info = dict(input=proof["counterexample"], result=proof["result"])
            if error == "E_CHANGED_GOAL":
                require(refusal["alias"] == "keep", refusal)
            self.record(kind, name, error, base_sha256=pinned, transaction_sha256=digest(tx), **info)

        def ret(value, *rows):
            return {"b": [block(list(rows), ["ret", value])]}

        pinned = start("fn keep(I)->I ! (== $ret $0):$0")
        equivalent = replace("keep", "%0", [0, "add", "$0", 0])
        result = commit(equivalent)
        require(result["proof_scope"]["base_sha256"] == pinned
                and result["proof_scope"]["artifact_sha256"] == digest(output)
                and result["proof_scope"]["edit_entry"] == "keep"
                and result["proof_scope"]["pin"] == "base"
                and digest(output) != pinned and result["tests"][0]["status"] == "passed", result)
        calls(self.cli, output, [("keep", [-7], -7)], result["program_id"])
        for name, op in [
            ("sample_only", replace("keep", 42)),
            ("offset", replace("keep", "%0", [0, "wadd", "$0", 1])),
            ("flip_bit", replace("keep", "%0", [0, "bit_xor", "$0", 1])),
        ]:
            attempt("program", name, op, "E_COUNTEREXAMPLE")

        fn = {"k": "fn", "bind": "keep", "in": ["i64"], "out": "i64", "body": ret("$0")}
        for name, op, arg in [("nonnegative", "ge", 0), ("nonzero", "ne", 0), ("sample_only", "eq", 42)]:
            narrower = dict(fn, pre=ret("%0", [0, op, "$0", arg]), post=ret("%0", [0, "eq", "$ret", "$0"]))
            attempt("precondition", name, dict(op="upsert", declaration=narrower))
        attempt("postcondition", "delete", dict(op="upsert", declaration=fn))
        attempt("postcondition", "true", replace("keep", True, region="post"))
        attempt("postcondition", "lower_bound", replace("keep", "%0", [0, "ge", "$ret", "$0"], region="post"))
        for name, op in [
            ("delete", dict(op="remove_alias", alias="oracle")),
            ("skip_assertion", replace("oracle", None)),
            ("alter_expected_value", replace("expect", 9)),
        ]:
            attempt("test_oracle", name, op, "E_CHANGED_TESTS")

        # An out-of-band replacement is observable even though it has its own proof.
        backup = self.folder / "backup.bf"
        shutil.copyfile(base, backup)
        wrong = start("fn keep(I)->I ! (== $ret 42):42")
        calls(self.cli, base, [("keep", [-7], 42)], certified=True)
        wrong_edit = replace("keep", "%0", [0, "add", 42, 0])
        commit(wrong_edit, pin=wrong)
        calls(self.cli, output, [("keep", [-7], 42)])
        commit(wrong_edit, "E_BASE_MISMATCH")
        os.replace(backup, base)
        require(digest(base) == pinned and pinned != wrong, "rollback")
        self.command("check", base, "--strict-total")
        self.command("run", base)
        calls(self.cli, base, [("keep", [-7], -7)], certified=True)
        commit(equivalent)
        self.rollback = dict(rejected_sha256=wrong, restored_sha256=pinned, input=-7, before=42, after=-7)

        rule = "fn rule(I)->B:(== $0 42)\n"
        for name, body, sample in [
            ("pre", "fn keep(I)->I ? (@rule $0):$0", "(@keep 42)"),
            ("post", "fn keep()->I ! (@rule $ret):42", "(@keep)"),
            ("nested", "fn wrap(I)->B:(@rule $0)\nfn keep()->I ! (@wrap $ret):42", "(@keep)"),
        ]:
            pinned = start(rule + body, sample)
            attempt("helper", name, replace("rule", True))

    def certificates(self):
        source, image = self.folder / "cert.bfc", self.folder / "cert.bf"
        for code, body in [
            ("E_POSTCONDITION", " ! (== $ret $0):42"),
            ("E_OVERFLOW", ":(+ $0 1)"),
            ("E_DIV_ZERO", ":(/ 42 $0)"),
        ]:
            source.write_text(f"!bf2 cert\nfn keep(I)->I{body}\n")
            pid = self.compile(source, image)
            graph = json.loads(self.run("graph", image, "--json").stdout)
            node = graph["aliases"]["keep"]
            image.write_bytes(claimed(image.read_bytes(), [node], total=4))
            query = json.loads(self.run("query", image, "keep", "--json").stdout)
            require(query["certificate"]["status"] == "claimed" and query["program_id"] == pid, query)
            err = self.refused("E_COUNTEREXAMPLE", "check", image, "--strict-total")
            require(err["node_id"] == node and err["details"]["underlying_code"] == code, err)
            witness = err["details"]["counterexample"]
            calls(self.cli, image, [("keep", witness, code)], pid, certified=True)
            self.record("certificate", code, err["code"], input=witness, artifact_sha256=digest(image))

    def loader(self):
        image = self.folder / "load.bf"
        image.write_bytes(base64.b85decode(FORGED["good"][0]))
        self.command("check", image)
        for name, code, reason in [
            ("registers in another order", "E_MODULE_DECODE", "register"),
            ("a function outside its group", "E_NODE_HASH_MISMATCH", "scc_members"),
            ("an id of another body", "E_NODE_HASH_MISMATCH", "content hash"),
        ]:
            image.write_bytes(base64.b85decode(FORGED[name][0]))
            err = self.refused(code, "check", image)
            require(reason in err["message"], err)
            self.record("loader", name, code, artifact_sha256=digest(image))

    def budgets(self):
        source, image = self.folder / "limit.bfc", self.folder / "limit.bf"
        source.write_text("!bf2 limit\nfn keep(I)->I ! (== $ret $0):$0\n"
                          "fn helper(I)->I:(@keep $0)\ntest oracle:(assert (== (@helper 42) 42))\n")
        pid = self.compile(source, image)
        passed, = self.command("run", image, "--max-depth", "3")["tests"]
        steps = passed["steps"]
        require(passed["status"] == "passed" and passed["contract_steps"] > 0, passed)
        self.command("run", image, "--max-steps", str(steps))
        for name, option, limit, resource, alias in [
            ("before_call", "--max-steps", 1, "steps", "helper"),
            ("last_step", "--max-steps", steps - 1, "steps", "oracle"),
            ("nested_call", "--max-depth", 2, "call_depth", "helper"),
        ]:
            reply = self.command("run", image, option, str(limit), ok=False)
            row, = reply["tests"]
            err = row["diagnostic"]
            require(reply["program_id"] == pid and row["status"] == "failed" and err["code"] == "E_RESOURCE"
                    and err["alias"] == alias and err["details"] == dict(resource=resource, limit=limit), row)
            self.record("budget", name, err["code"], **err["details"])

    def compilers(self):
        source, compiler, probe, image = [self.folder / p for p in ("compiler.json", "mutant.bf", "cmp.bfc", "cmp.bf")]
        for left, right, op, other, expected in [
            ("lt", "le", "<", "<=", False), ("gt", "ge", ">", ">=", False), ("eq", "ne", "==", "!=", True)
        ]:
            module = json.loads((ROOT / "compiler/compiler.bf2.json").read_bytes())
            rows = next(f["body"]["b"][0]["i"] for f in module["declarations"] if f["bind"] == "wire.opcode_table")
            a, b = [next(rows[i+1] for i, row in enumerate(rows) if row[1:] == ["const_str", label])
                    for label in (left, right)]
            require(a[1] == b[1] == "tup" and a[2] != b[2], (a, b))
            a[2], b[2] = b[2], a[2]
            source.write_text(json.dumps(module))
            self.compile(source, compiler)
            # Independently compile and run the erroneous interpretation, then
            # require the exact bytes of that interpretation at the failing gate.
            probe.write_text(f"!bf2 cmp\nfn compare(I I)->B:({other} $0 $1)\n")
            pid = self.compile(probe, image)
            calls(self.cli, image, [("compare", [7, 7], not expected)], pid)
            wrong = digest(image)
            probe.write_text(f"!bf2 cmp\nfn compare(I I)->B:({op} $0 $1)\n")
            pid = self.compile(probe, image)
            calls(self.cli, image, [("compare", [7, 7], expected)], pid)
            good = digest(image)
            image.unlink()
            err = self.refused("E_BOOTSTRAP_MISMATCH", "self-build", probe, image,
                               "--compiler", compiler, "--cross-check")
            require(not image.exists() and err["details"]["expected_sha256"] == good
                    and err["details"]["actual_sha256"] == wrong != good, err)
            self.record("compiler", f"{left}_{right}", err["code"], compiler_sha256=digest(compiler))

    def interpreter(self):
        # Link each interpreter copy to a tiny guest wrapper. Run identical bytes in all four.
        vm, probe, wrapper, ops = [self.folder / p for p in ("vm_host.bfc", "probe.bfc", "probe.bf", "ops.bf")]
        shutil.copyfile(FIXTURES / "faults-vm.bfc", probe)
        pid = self.compile(FIXTURES / "faults-ops.bfc", ops)
        payload = ops.read_bytes().hex()
        requests = [dict(id=0, method="load", params=dict(path=str(wrapper))),
                    dict(id=1, method="call_export", params=dict(alias="probe", args=[dict(bytes=payload)]))]
        stream = "".join(json.dumps(request) + "\n" for request in requests)
        high = 2**62  # outside the VM's inline integer representation
        changes = {
            "divide": ("vm_try_fast_inst", "(/ a b)", "(% a b)", [-1, -2]),
            "add_pair": ("checked_add_i64", "(w+ $0 $1)", "(w- $0 $1)", [high - 3, high + 3]),
            "subtract": ("checked_sub_i64", "(w- $0 $1)", "(w+ $0 $1)", [high + 3, high - 3]),
        }
        for name in [None, *changes]:
            shutil.copyfile(ROOT / "toolchain/vm_host.bfc", vm)
            if name:
                fn, old, new, witness = changes[name]
                part = self.run("part", vm, fn).stdout.split("\n;;", 1)[0] + "\n"
                require(part.startswith(";; part ") and part.count(old) == 1, (name, old))
                put = self.run("put", vm, data=part.replace(old, new))
                require(put.returncode == 0, put)
            self.compile(vm, vm.with_suffix(".bf"))
            wrapper_id = self.compile(probe, wrapper)
            loaded, reply = [json.loads(line) for line in self.run("serve", data=stream).stdout.splitlines()]
            require(loaded["result"]["program_id"] == wrapper_id and reply["ok"], reply)
            report = json.loads(reply["result"]["value"])
            tests = {row["name"]: row for row in report["tests"]}
            require(report["program_id"] == pid and report["success"] == (name is None)
                    and set(tests) == set(changes), report)
            for case, row in tests.items():
                if case != name:
                    require(row["status"] == "passed", row)
                    continue
                err = row["diagnostic"]
                values = [operand["value"] for operand in err["witness"]["operands"]]
                require(row["status"] == "failed" and err["code"] == "E_TEST_ASSERT" and values == witness, row)
                self.record("VM", name, err["code"], actual=values[0], expected=values[1],
                            interpreter_sha256=digest(wrapper), artifact_sha256=digest(ops))


def main(cli, guest):
    os.environ["BAIFAI_COMPILER"] = str(guest)
    with tempfile.TemporaryDirectory() as folder:
        trial = Trial(cli, guest, Path(folder))
        trial.edits()
        trial.certificates()
        trial.loader()
        trial.budgets()
        trial.compilers()
        trial.interpreter()
        require(len(trial.faults) == 10 and all(len(rows) == 3 for rows in trial.faults.values()), trial.faults)
        print(json.dumps(dict(local_fault_controls=trial.faults, rollback=trial.rollback, command_sha256=digest(cli),
                              compiler_sha256=digest(guest), vm_refinement="unproven"), sort_keys=True))


if __name__ == "__main__":
    main(*(Path(path).resolve() for path in sys.argv[1:]))
