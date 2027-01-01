"""Regression controls for one guest compiler translating its own wire source."""
import json
from pathlib import Path

from guarantees import digest, require

# The generated statements import these definitions. A change of meaning requires review
# even if all theorem names and generated witnesses stay identical.
PRESERVATION = "110f07ef588e9e6110d3c662ccfc126c28d5e72adf805410186d958080c312c7"


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate field in compiler evidence")
    return result


def compiler_replay(root, guest, prover, pin):
    """Compare the fresh kernel and replay outputs to the reviewed compiler edition."""
    def read(path):
        return json.loads(path.read_bytes(), object_pairs_hook=unique)

    out = root / "target/semantics"
    case = out / "compiler"
    lineage = root / "lineage"
    tip = read(lineage / "lineage.json")["versions"][-1]
    published = lineage / f'v{tip["version"]}'
    baseline, = [r for r in read(root / "verification/results.json") if r["case"] == "compiler"]
    source = digest(root / "compiler/compiler.bf2.json")
    image = digest(guest)
    toolchain = (prover / "formal/lean-toolchain").read_text().strip()
    require(source == digest(prover / "fixtures/latest.bf2.json") == tip["source_sha256"]
            == digest(published / "compiler.json"), "compiler source outside reviewed edition")
    require(image == tip["binary_sha256"] == digest(published / "compiler.bf"),
            "guest outside reviewed edition")
    expected = {
        "source.json": source, "built.bf": image, "output.bf": image, "verified.bf": image,
        "Witness.lean": digest(published / "Witness.lean"), "labels.json": digest(published / "labels.json"),
        "Entry.lean": digest(published / "Entry.lean"),
    }
    locations = {"Entry.lean": out / "guest", "Preservation.lean": root / "verification"}
    expected["Preservation.lean"] = PRESERVATION
    evidence = {name: digest(locations.get(name, case) / name) for name in expected}
    receipt = read(case / "verified.json")

    def check(row, files):
        for name, value in expected.items():
            require(files.get(name) == value, f"{name} differs from the reviewed compiler edition")
        require(row["source_sha256"] == row["wire_sha256"] == source
                and row["compiler_sha256"] == row["output_sha256"] == image
                and row["checked_bytes"] == guest.stat().st_size and row["program_id"] == tip["program_id"]
                and row["witness_sha256"] == files["Witness.lean"] and row["labels_sha256"] == files["labels.json"]
                and row["lean_toolchain"] == toolchain
                and row["library_theorem"] == "program" and row["lean_regions"] == row["regions"] > 0
                and row["replay_rows"] > 0, "incomplete compiler translation")
        require(json.dumps(row, sort_keys=True) == json.dumps(baseline, sort_keys=True),
                "compiler replay differs from published evidence")

    check(receipt, evidence)
    # Keep the actual proof files intact. Corrupt one observed digest or claim at a time.
    rejected = []

    def refuse(label, row, files):
        try:
            check(row, files)
        except AssertionError:
            rejected.append(label)
        else:
            raise AssertionError(("accepted invalid compiler evidence", label))

    for name in evidence:
        refuse(name, receipt, {**evidence, name: "0" * 64})
    for field, value in (("library_theorem", ""), ("lean_toolchain", ""), ("lean_regions", 0),
                         ("replay_rows", receipt["replay_rows"] - 1), ("compiler_sha256", source),
                         ("output_sha256", source), ("source_sha256", image), ("wire_sha256", image),
                         ("program_id", image), ("witness_sha256", image), ("labels_sha256", image)):
        refuse(field, {**receipt, field: value}, evidence)
    return dict(receipt, prover=pin, receipt_sha256=digest(case / "verified.json"),
                entry_sha256=evidence["Entry.lean"], preservation_sha256=PRESERVATION,
                harness_sha256=digest(Path(__file__)),
                rejected_controls=rejected, scope="one_projected_ssa_translation_under_shared_operations",
                compiler_correctness_all_inputs="unproven", checker_soundness="unproven",
                vm_refinement="unproven", native_refinement="unproven")
