"""Regression tests for the independent review of the guarded compiler.

This is a repository-local record of a review, never operator authorization.
Do not regenerate the review pins from a proposed implementation.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

from guarantees import digest, require
from self_proof_pipeline import WIRE

TESTS = Path(__file__).resolve().parent
DOCUMENT = TESTS.parent / "verification/guarded-result-review.md"
REVIEW = "999069a97cebe13a40c024237d097c0a0058361ec51d8647a62a37bd755d22ed"
SOURCES = "29dc26a39eca01cb9be0578ea2828400e5cbd04222b32205e5b4aaefed24efe4"
NODES = "9aa544fd220d576b73629d0966ad257957503d6295894b5befb025ee2cb196cf"
SOURCE = "dc177a303c13317dcf7b2777a3f433aacd659b621e124fdc1e92e9bd9e5bafb5"
IMAGE = "2c6891f4e08dde0219fa41fe6382aae36cfc63efde109b87a1724236e451b53d"
PROGRAM = "09a7e0171f8f41f0d7300ca2ff0a939b6a7c1c4d96eed39cba23231abbcbbaf2"
EXAMPLE = "a929ddb51fe326b98176aa9cb4a9588c246e562448d81a7324c3258f15127410"
BINARY = "281ed7616b91b7040844f300d142c67181747526515cd31fad8e6dee653d277e"
ROW = re.compile(r"^\| `([\w.]+)` \| \[([a-z_]+)\]\(\.\./tests/self_proof_\2\.py\) "
                 r"\| (Local|Composed|Open) \| ([^|\n]+) \|$", re.M)


def fingerprint(table):
    return sha256(json.dumps(table, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def review_rows(doc, nodes):
    rows = ROW.findall(doc)
    require(len(rows) == 182 and {r[0] for r in rows} == set(nodes) and len(nodes) == 182,
            "incomplete or duplicate review")
    require(fingerprint(nodes) == NODES, "unreviewed guarded node")
    require(sha256(doc.encode()).hexdigest() == REVIEW, "changed independent judgment")
    return rows


def proof_sources(rows):
    names = {r[1] for r in rows} | {"guarded", "successor", "signed", "visited"}
    return {k: digest(TESTS / ("self_proof_" + k + ".py")) for k in names}


def check_sources(table):
    require(fingerprint(table) == SOURCES, "changed result sources")


def controls(doc, nodes, sources):
    def refuse(action, reason):
        try:
            action()
        except AssertionError as err:
            require(str(err) == reason, ("unexpected review failure", err))
        else:
            raise AssertionError("accepted " + reason)
    missing = ROW.sub("", doc, count=1)
    refuse(lambda: review_rows(missing, nodes), "incomplete or duplicate review")
    duplicate = doc + ROW.search(doc).group() + "\n"
    refuse(lambda: review_rows(duplicate, nodes), "incomplete or duplicate review")
    stale = dict(nodes, **{"wire.parse_type": nodes["wire.parse_type_walk"]})
    refuse(lambda: review_rows(doc, stale), "unreviewed guarded node")
    refused = doc.replace("| Open | Verify header", "| Local | Verify header", 1)
    refuse(lambda: review_rows(refused, nodes), "changed independent judgment")
    refuse(lambda: check_sources(dict(sources, binary=sources["graphs"])), "changed result sources")


def inputs():
    require(sha256(WIRE).hexdigest() == EXAMPLE, "changed entry fixture")
    cases = {
        "valid": WIRE,
        "duplicate": WIRE.replace(b'"ir_version":2', b'"ir_version":0,"ir_version":2'),
        "unknown": WIRE.replace(b'"ir_version":2', b'"ir_version":2,"unseen":true'),
        "synonym": WIRE.replace(b'"bind":"example"', b'"bind":"example","name":"test"'),
        "declaration": WIRE.replace(b'"k":"fn"', b'"k":"fn","unseen":true'),
        "leading_zero": WIRE.replace(b'"ir_version":2', b'"ir_version":02'),
        "newline": WIRE.replace(b'reader', b'read\ner'),
        "mock_on_function": WIRE.replace(b'"k":"fn"', b'"k":"fn","mocks":{}'),
    }
    require(len(set(cases.values())) == len(cases), "unchanged wire control")
    return cases


def check_driver(cli, folder, image, cases):
    refused = {}
    for key, data in cases.items():
        src = folder / (key + ".bf2.json")
        src.write_bytes(data)
        for cross in (False, True):
            out = folder / (key + ("-cross.bf" if cross else ".bf"))
            command = [cli, "self-build", src, out, "--compiler", image, "--json", "--full"]
            proc = subprocess.run(command + (["--cross-check"] if cross else []),
                                  text=True, stdout=subprocess.PIPE, timeout=120)
            report = json.loads(proc.stdout)
            require(not report.get("omitted") and src.read_bytes() == data, key)
            if key == "valid":
                require(proc.returncode == 0 and report["success"] and report["cross_checked"] is cross
                        and report["compiler_sha256"] == IMAGE and report["wire_sha256"] == EXAMPLE
                        and not report["partial"] and report["sha256"] == digest(out) == BINARY,
                        "driver failed on valid source")
            else:
                code = "E_MODULE_SHAPE" if key == "mock_on_function" else "E_WIRE"
                require(proc.returncode == 1 and report["success"] is False and not out.exists()
                        and report["diagnostics"][0]["code"] == code, ("lost input refusal", key, cross))
                refused[key] = code
    return refused


def observe_export(cli, image, cases):
    # Never require the export to accept malformed inputs. A future repair
    # can refuse them. A transport failure or a trap is not a refusal.
    requests = [dict(id=0, method="load", params=dict(path=str(image)))]
    for i, data in enumerate(cases.values(), 1):
        params = dict(alias="selfhost.compile_wire_to_bf", args=[dict(bytes=data.hex())])
        requests.append(dict(id=i, method="call_export", params=params))
    stream = "".join(json.dumps(q) + "\n" for q in requests)
    proc = subprocess.run([cli, "serve"], input=stream, text=True,
                          stdout=subprocess.PIPE, timeout=120, check=True)
    answers = [json.loads(row) for row in proc.stdout.splitlines()]
    require([a["id"] for a in answers] == list(range(len(requests)))
            and all(a["ok"] for a in answers) and answers[0]["result"]["program_id"] == PROGRAM,
            "failed guarded export call")
    accepted = {}
    for key, reply in zip(cases, answers[1:]):
        result = reply["result"]["value"]
        if result["tag"] == 1:
            output = sha256(bytes.fromhex(result["val"]["bytes"])).hexdigest()
            if key == "valid":
                require(output == BINARY, "wrong valid export result")
            else:
                accepted[key] = output
        else:
            require(key != "valid" and result["tag"] == 0
                    and result["val"].startswith(("E_WIRE:", "E_MODULE_SHAPE:")), key)
    return accepted


def check_review(cli, root, guarded, ledger, lean):
    image = root / "guarded/progress.bf"
    require(guarded["source_sha256"] == SOURCE and guarded["candidate_sha256"] == digest(image) == IMAGE
            and guarded["program_id"] == PROGRAM, "different guarded compiler")
    rows = ledger["guarded"]["functions"]
    nodes = {name: row["node_id"] for name, row in rows.items()}
    require(nodes == guarded["proved_functions"] and all(r["strict"] is True for r in rows.values())
            and (not lean or all(r["external_equation"] is True for r in rows.values()))
            and {n for n, r in rows.items() if r["declared_result_proven"]}
            == {"wire.parse_type", "wire.parse_type_walk"}, "different result inventory")
    doc = DOCUMENT.read_bytes().decode()
    audit = review_rows(doc, nodes)
    sources = proof_sources(audit)
    check_sources(sources)
    controls(doc, nodes, sources)
    folder = root / "review"
    folder.mkdir()
    cases = inputs()
    driver = check_driver(cli, folder, image, cases)
    raw = observe_export(cli, image, cases)
    require(digest(image) == IMAGE and digest(DOCUMENT) == REVIEW, "review inputs changed")
    check_sources(proof_sources(audit))
    return dict(review_sha256=REVIEW, proof_sources_sha256=SOURCES, nodes_sha256=NODES,
                harness_sha256=digest(Path(__file__)), reviewed=len(audit), kernel_run=lean,
                dispositions=dict(Counter(row[2] for row in audit)),
                open_requirements=sorted(row[0] for row in audit if row[2] == "Open"),
                driver_refusals=driver, driver_cross_check_modes=[False, True],
                malformed_inputs_accepted_by_raw_export=raw, operator_authorization=False,
                complete_functional_correctness="unproven")
