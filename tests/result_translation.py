"""Opt-in independent translation replay for four development compilers.

Use the locked prover, the pinned entry and the standard recording pipeline.
This establishes one translation per wire, not correctness on other inputs.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from guarantee_compiler import unique
from guarantees import digest, require
import result_contracts as contract
import next_results as extra
import result_member as member

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "evolution/prover.lock"
GUEST = ROOT / "target/baifai/rebuilt.bf"
CLI = ROOT / "target/cli/baifai"
TREE = "f28d344a9043b2065dbf770e1c952e4b5a1267cc"
ENTRY = "e1ecab6985814e6b205fd3bec2028c1e03b266cdecf5625962798b85ef128beb"


def prepare(folder):
    base = folder / "guarded.json"
    base.write_text(member.base.edition())
    source = folder / "member.json"
    source.write_text(member.edition(base))
    files = {name:member.PATCH.with_name(name+"-results.json") for name in contract.FAMILIES}
    posts = contract.requirements(files)
    fixed = folder / "native.json"
    fixed.write_text(contract.wire(contract.edition(source,{k:v for k,v in posts.items() if k!="json.push_node"})))
    append = folder / "append.json"
    append.write_text(contract.wire(contract.edition(source,posts)))
    require(digest(extra.PATCH)==extra.SHA, "changed additional requirements")
    added = json.loads(extra.PATCH.read_bytes(),object_pairs_hook=unique)
    require(added.keys()==extra.NAMES and posts.keys().isdisjoint(added), "overlapping result sets")
    latest = folder / "additional.json"
    latest.write_text(contract.wire(contract.edition(source,{**posts,**added})))
    return {source:(member.SOURCE,member.IMAGE,member.PROGRAM,196),
            fixed:(*contract.REBUILD,222),append:(*contract.APPEND,223),
            latest:(extra.SOURCE,extra.IMAGE,extra.PROGRAM,225)}


def check(path,identity,record):
    source,binary,program,regions = identity
    receipt = record/"verified.json"
    data = json.loads(receipt.read_bytes(),object_pairs_hook=unique)
    trace = json.loads((record/"record/result.json").read_bytes(),object_pairs_hook=unique)
    # Compare the two outputs, the independently recorded execution, and the
    # input bytes. A positive row count alone cannot exclude a partial replay.
    require(trace["status"]=="returned" and trace["rows"]>0 and trace["contract_steps"]>0
            and digest(record/"record/input")==digest(path)==source
            and digest(record/"record/compiler.bf")==digest(GUEST)==ENTRY
            and trace["output_sha256"]==digest(record/"record/output.bf")==binary
            and digest(record/"verified.bf")==digest(record/"built.bf")==binary
            and trace["output_bytes"]==(record/"verified.bf").stat().st_size,
            ("inconsistent trace",path.name))
    expected = dict(case="extra-"+source,source_sha256=source,wire_sha256=source,
                    compiler_sha256=ENTRY,output_sha256=binary,program_id=program,
                    checked_bytes=trace["output_bytes"],library_theorem="program",
                    lean_toolchain=member.VERSION,regions=regions,lean_regions=regions,
                    replay_rows=trace["rows"],witness_sha256=digest(record/"Witness.lean"),
                    labels_sha256=digest(record/"labels.json"))
    def complete(row):
        return all(type(row.get(k)) is type(v) and row[k]==v for k,v in expected.items())

    require(complete(data),("incomplete translation",path.name))
    for k,v in expected.items():
        wrong = dict(data)
        wrong.pop(k)
        require(not complete(wrong) and not complete({**data,k:v-1 if type(v) is int else v+"x"}),
                ("accepted stale or absent translation evidence",k))
    return dict(data,receipt_sha256=digest(receipt),rejected_controls=2*len(expected))


def replay(folder):
    files = [CLI,GUEST,LOCK,Path(__file__),ROOT/"verification/run.py",
             Path(contract.__file__),Path(extra.__file__),extra.PATCH]
    before = list(map(digest,files))
    repo = Path(os.environ.get("BAIFAI_PROVER",ROOT.parent/"BAIFAIProver")).resolve()
    git = ["git","--no-replace-objects","-C",repo]
    pin = LOCK.read_text().strip()
    require(len(pin)==40 and set(pin)<=set("0123456789abcdef") and digest(GUEST)==ENTRY
            and subprocess.check_output([*git,"rev-parse","--verify",pin+"^{tree}"],text=True).strip()==TREE,
            "review changed prover or compiler")
    src = folder/"prover"
    src.mkdir()
    subprocess.run(["tar","-x","-C",src],input=subprocess.check_output([*git,"archive",pin]),check=True)
    env = dict(os.environ,BAIFAI_PROVER=str(src),BAIFAI_PROVER_TARGET=str(folder/"build"),
               BAIFAI_COMPILER=str(GUEST))
    proposals = prepare(folder)
    records = {}
    for path,identity in proposals.items():
        require(digest(path)==identity[0],("different source",path.name))
        record = ROOT/"target/semantics"/("extra-"+identity[0])
        (record/"verified.json").unlink(missing_ok=True)
        records[path] = record
    subprocess.run([sys.executable,"-B","verification/run.py",*proposals],cwd=ROOT,
                   env=env,check=True,stdout=sys.stderr)
    results = {p.stem:check(p,t,records[p]) for p,t in proposals.items()}
    require(list(map(digest,files)) == before,"changed inputs during translation replay")
    print(json.dumps(dict(prover=pin,cli_sha256=before[0],compiler_sha256=ENTRY,
                          checks=results,vm_refinement="unproven"),sort_keys=True))


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        replay(Path(tmp))
