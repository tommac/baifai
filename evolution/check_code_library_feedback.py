"""Require every code-library optimization note to enter a tracked evolution route."""
import copy
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = Path("evolution/code_library_feedback.json")
LIBRARY_PREFIX = "codeLibrary/"  # evidence paths with this prefix are inside the code library
NOT_CHECKED = "not checked: the code library (tommac/baifai-library) is not next to this checkout"
ITERATIONS = Path("evolution/ITERATIONS.md")
ENTRIES = Path("evolution/ledger")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value, label):
    require(isinstance(value, str) and bool(value.strip()), f"missing {label}")
    return value.strip()


def library(root):
    """The code library: $BAIFAI_LIBRARY_REPO, the codeLibrary link, or ../baifai-library."""
    env = os.environ.get("BAIFAI_LIBRARY_REPO")
    for candidate in ([Path(env)] if env else []) + [root / "codeLibrary", root.parent / "baifai-library"]:
        if (candidate / "catalog.json").is_file():
            return candidate.resolve()
    return None


def located(root, lib, relative):
    if relative.startswith(LIBRARY_PREFIX):
        return lib / relative[len(LIBRARY_PREFIX):]
    return root / relative


def table_rows(path):
    lines = [line.strip() for line in path.read_text().splitlines() if line.strip().startswith("|")]
    require(len(lines) >= 3, f"{path.name}: the table is missing entries")
    rows = []
    for line in lines[2:]:
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip("|"))]
        require(len(cells) == 4 and all(cells), f"malformed {path.name} row: {line}")
        rows.append(dict(iteration=cells[0], evidence=cells[1],
                         proposal_and_test=cells[2], status=cells[3]))
    return rows


def iteration_rows(root):
    """The ledger: the table ITERATIONS.md, and one file for each entry since 26 December 2026."""
    rows = table_rows(Path(root) / ITERATIONS)
    named = {row["iteration"] for row in rows}
    for path in sorted((Path(root) / ENTRIES).glob("*.md")):
        entry = table_rows(path)
        require(len(entry) == 1, f"{path.name}: a file of the ledger has one entry")
        require(entry[0]["iteration"] not in named, f"{path.name}: the ledger has an entry of this name")
        named.add(entry[0]["iteration"])
        rows += entry
    return rows


def validate(root=ROOT, iterations=None, data=None, catalog=None):
    """Return coverage evidence without voting or modifying the signed population."""
    root = Path(root)
    lib = library(root)
    if lib is None:
        return {"unsigned": True, "signed_population_changed": False, "coverage": NOT_CHECKED}
    data = json.loads((root / REGISTRY).read_text()) if data is None else data
    catalog = json.loads((lib / "catalog.json").read_text()) if catalog is None else catalog
    iterations = iteration_rows(root) if iterations is None else iterations
    require(data.get("schema_version") == 1, "unsupported code-library feedback schema")
    require(data.get("unsigned") is True and data.get("signed_population_changed") is False,
            "code-library feedback must remain unsigned and separate from the population")
    text(data.get("routing_rule"), "routing rule")
    text(data.get("evidence_limits"), "evidence limits")

    proposals = data.get("proposals")
    practices = data.get("practices")
    require(isinstance(proposals, list) and proposals, "code-library proposals are missing")
    require(isinstance(practices, list) and practices, "code-library practices are missing")
    proposal_ids = [text(p.get("proposal_id"), "proposal id") for p in proposals]
    practice_ids = [text(p.get("id"), "practice id") for p in practices]
    require(len(proposal_ids) == len(set(proposal_ids)), "duplicate code-library proposal id")
    require(len(practice_ids) == len(set(practice_ids)), "duplicate code-library practice id")
    known_proposals = set(proposal_ids)

    ledger = {row["iteration"]: row for row in iterations}
    require(len(ledger) == len(iterations), "duplicate iteration-ledger name")
    proposal_rows = set()
    for proposal in proposals:
        pid = proposal["proposal_id"]
        for field in ("observation", "recommendation", "acceptance_test", "implementation_status"):
            text(proposal.get(field), f"{pid} {field}")
        name = text(proposal.get("ledger_iteration"), f"{pid} ledger iteration")
        require(name not in proposal_rows, f"duplicate proposal ledger row: {name}")
        proposal_rows.add(name)
        require(name in ledger, f"missing code-library ledger row: {name}")
        row = ledger[name]
        require(pid in row["proposal_and_test"], f"ledger row does not name {pid}: {name}")
        require("unsigned" in row["status"], f"proposal is not marked unsigned: {name}")
        evidence = proposal.get("evidence")
        require(isinstance(evidence, list) and evidence, f"missing evidence for {pid}")
        for relative in evidence:
            require(isinstance(relative, str) and relative and not Path(relative).is_absolute(),
                    f"invalid evidence path for {pid}")
            require(located(root, lib, relative).is_file(), f"missing evidence for {pid}: {relative}")

    code_library_rows = {name for name in ledger if name.startswith("Code library:")}
    require(code_library_rows == proposal_rows,
            f"unregistered code-library ledger rows: {sorted(code_library_rows ^ proposal_rows)}")

    mapped_notes = []
    for practice in practices:
        label = practice["id"]
        for field in ("title", "observation", "guidance", "acceptance_test"):
            text(practice.get(field), f"{label} {field}")
        references = practice.get("proposal_ids")
        require(isinstance(references, list), f"missing proposal routes for {label}")
        require(len(references) == len(set(references)), f"duplicate proposal route for {label}")
        require(set(references) <= known_proposals, f"unknown proposal route for {label}")
        notes = practice.get("catalog_optimization_notes")
        require(isinstance(notes, list), f"missing catalog note list for {label}")
        for note in notes:
            mapped_notes.append(text(note, f"{label} catalog optimization note"))

    programs = catalog.get("programs")
    require(isinstance(programs, list) and catalog.get("program_count") == len(programs),
            "code-library catalog count is inconsistent")
    catalog_notes = []
    for program in programs:
        path = text(program.get("path"), "catalog program path")
        require((lib / path).is_file(), f"missing catalog source: {path}")
        catalog_notes.append(text(program.get("optimization"), f"catalog optimization for {path}"))
    require(len(mapped_notes) == len(set(mapped_notes)), "duplicate catalog optimization mapping")
    require(set(mapped_notes) == set(catalog_notes),
            "unmapped or stale catalog optimization notes: " +
            repr(sorted(set(mapped_notes) ^ set(catalog_notes))))

    return {
        "unsigned": True,
        "signed_population_changed": False,
        "catalog_programs": len(programs),
        "catalog_optimization_notes": len(set(catalog_notes)),
        "practices": len(practices),
        "proposals": len(proposals),
        "ledger_rows": len(proposal_rows),
        "coverage": "complete",
    }


def self_test(root=ROOT, iterations=None):
    """Prove that missing routes fail closed, without changing any source file."""
    root = Path(root)
    lib = library(root)
    if lib is None:
        return [NOT_CHECKED]
    base_data = json.loads((root / REGISTRY).read_text())
    base_catalog = json.loads((lib / "catalog.json").read_text())
    iterations = iteration_rows(root) if iterations is None else iterations
    checks = []

    def reject(label, expected, *, data=None, catalog=None, rows=None):
        try:
            validate(root, rows or iterations, data or base_data, catalog or base_catalog)
        except ValueError as error:
            require(expected in str(error), f"{label} gave the wrong diagnostic: {error}")
            checks.append(label)
            return
        raise ValueError(f"coverage self-test did not reject {label}")

    catalog = copy.deepcopy(base_catalog)
    catalog["programs"][0]["optimization"] = "A new optimization note without an evolution route."
    reject("unmapped_catalog_note", "unmapped or stale catalog optimization notes", catalog=catalog)

    data = copy.deepcopy(base_data)
    data["practices"][1]["catalog_optimization_notes"].append(
        data["practices"][0]["catalog_optimization_notes"][0])
    reject("duplicate_mapping", "duplicate catalog optimization mapping", data=data)

    data = copy.deepcopy(base_data)
    data["proposals"][0]["acceptance_test"] = ""
    reject("missing_acceptance_test", "missing wire.byte_fold acceptance_test", data=data)

    rows = [row for row in iterations if row["iteration"] != "Code library: byte folds"]
    reject("missing_ledger_row", "missing code-library ledger row", rows=rows)

    require(any("\\|\\|" in row["proposal_and_test"] for row in iterations),
            "escaped-pipe parser fixture disappeared")
    checks.append("escaped_pipes_remain_one_row")
    return sorted(checks)


if __name__ == "__main__":
    report = validate()
    if "--self-test" in sys.argv[1:]:
        report["negative_checks"] = self_test()
    print(json.dumps(report, indent=2, sort_keys=True))
