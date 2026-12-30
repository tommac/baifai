"""Optional kernel tests for exact guest bytes against a separately pinned development model.

This exercise does not upgrade an execution claim. The model has its own operation meanings.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from guarantee_division import full_division
from guarantees import calls, digest, require

VERSION = "leanprover/lean4:v4.37.1"
# These development sources include files outside the released translation checker's revision.
# Copy only these sources. Never use a build or an import path from the other checkout.
SOURCES = {
    "SafeDiv": "d44e902c228f837af0ae30f879d5339cf135ad04326e5b23bb13c73b7f8f5ff8",
    "ULEB": "f7dd7cebde717cd6896bfd6c9c74671d66314e41348a522b898351ea92d10d95",
    "Guest": "c598a0559828c39bc5aeabbf7416b6b6c4343e5caeaec65d602f80d0c9e581fd",
    "Intervals": "c8a39472c4839dc1be63cbedcac62bbb989f01ea14b73a38caa4fcfc7117276d",
    "Checker": "ff65c9db223e5ed458b29ae5023ed7e78bc8f64d5c79d4a1945f638b9ea6e0c9",
    "Decode": "6d9a82dca328cf11f9bf5ab224d905063c32d828a330268e8a9ba4cb8cbd0660",
    "Division": "134015eb38003338fd61dc5de21e085a42ef514b0e58126d99c3d5d06d29ed97",
}
ARTIFACT = "b2b6263b88afce7338d432fc7f85c9712011bfa10810c3cc1f54dd0cb60539c2"

# Kernel assertions for this single container layout. The model's decoder takes only a
# pure body. Show explicitly which bytes are omitted (the postcondition and certificate).
ASSERTIONS = """
import BAIFAIProver.Division
import BAIFAIProver.Guest
open BAIFAIProver BAIFAIProver.SafeDiv BAIFAIProver.Safety BAIFAIProver.Safety.Division
set_option maxRecDepth 16384
set_option maxHeartbeats 4000000
def image : List Nat := IMAGE_BYTES
theorem layout :
    image.length = 551 ∧
    image.take 16 = [66,65,73,70,65,73,0,2,6,0,0,0,247,1,0,0] ∧
    (image.drop 48).take 5 = [2,0,0,0,25] ∧
    (image.drop 78).take 14 = [1,2,1,8,115,97,102,101,95,100,105,118,0,1] ∧
    (image.drop 124).take 4 = [44,1,0,0] ∧
    (image.drop 428).take 2 = [1,0] ∧
    (image.drop 430).take 32 = (image.drop 92).take 32 ∧
    (image.drop 462).take 1 = [1] ∧
    (image.drop 463).take 32 = (image.drop 92).take 32 ∧
    image[138]? = some 1 := by decide +kernel
def bodyOnly : List Nat := (image.drop 128).take 10 ++ [0] ++ (image.drop 283).take 145
theorem bytesMatch : bodyOnly = raw := by decide +kernel
theorem exactResult (a b f : Int) (ha : Fits a) (hf : Fits f) :
    Division.run bodyOnly a b f =
    some (if b = 0 ∨ (a = -9223372036854775808 ∧ b = -1) then f else a.tdiv b) := by
  rw [bytesMatch]
  exact Division.result a b f ha hf
#print axioms layout
#print axioms bytesMatch
#print axioms exactResult
#print axioms BAIFAIProver.Safety.certify_sound
#print axioms BAIFAIProver.ULEB.u8_correct
#print axioms BAIFAIProver.ULEB.guest_correct
"""


def one_model(cli, guest, prover, root):
    tool_ids = digest(cli), digest(guest)
    source = root / "BAIFAIProver"
    source.mkdir()
    for name, sha in SOURCES.items():
        filename = name + ".lean"
        data = (prover / "formal/BAIFAIProver" / filename).read_bytes()
        require(hashlib.sha256(data).hexdigest() == sha, ("unreviewed development model", filename))
        (source / filename).write_bytes(data)

    def lean(*args):
        run = subprocess.run(["lean", "+" + VERSION, *args], cwd=root, text=True,
                             env=dict(os.environ, LEAN_PATH=str(root)), timeout=120,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        require(run.returncode == 0 and "sorry" not in run.stdout, (args, run.stdout[:1500]))
        return run.stdout

    for name in SOURCES:
        lean("-R", root, "-o", source / (name + ".olean"), source / (name + ".lean"))
    row = full_division(cli, guest, root)[0]
    image = root / "original-full.cert.bf"
    require(digest(image) == row["certified_sha256"] == ARTIFACT, "review the container layout or artifact")
    data = image.read_bytes()
    require(hashlib.sha256(data[48:]).digest() == data[16:48], "bad payload digest")
    check = root / "ModelTest.lean"
    check.write_text(ASSERTIONS.replace("IMAGE_BYTES", str(list(data))))
    output = lean("-R", root, check)
    claims = re.findall(r"^'([^']+)' (?:does not depend on any axioms|depends on axioms: \[([^\]]*)\])$",
                        output, re.M)
    expected = {"layout", "bytesMatch", "exactResult", "BAIFAIProver.Safety.certify_sound",
                "BAIFAIProver.ULEB.u8_correct", "BAIFAIProver.ULEB.guest_correct"}
    require(len(claims) == len(expected) and {n for n, _ in claims} == expected, output)
    for name, deps in claims:
        require(set(deps.split(", ")) <= {"", "propext", "Classical.choice", "Quot.sound"}, (name, deps))

    # Concrete compiler calls are a separate regression check on the manual encoder models.
    values = sorted(set(range(257)) | {-(2**63), -1, 2**63-1}
                    | {2**k + d for k in (7, 14, 21, 28, 32) for d in (-1, 0, 1)})
    checks = []
    for x in values:
        v = x % 2**32
        encoded = bytearray()
        while v >= 128:
            encoded.append(128 | (v % 128))
            v //= 128
        encoded.append(v)
        checks.extend([("bin.u8", [x], {"bytes": bytes([x % 256]).hex()}),
                       ("bin.uleb128", [x], {"bytes": encoded.hex()})])
    calls(cli, guest, checks)
    require(tool_ids == (digest(cli), digest(guest)), "toolchain changed")
    return dict(lean=VERSION, sources=SOURCES, artifact_sha256=ARTIFACT, test_sha256=digest(check),
                cli_sha256=tool_ids[0], compiler_sha256=tool_ids[1], axioms=dict(claims),
                modeled="division_body_without_postcondition", encoder_vm_tests=len(checks),
                vm_refinement="unproven", native_refinement="unproven")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(one_model(*(Path(p).resolve() for p in sys.argv[1:]), Path(tmp).resolve())))
