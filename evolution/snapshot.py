"""Preserve a dated public report after a complete, fresh release check."""
import datetime
import json
import argparse

from gate import HERE, OUT, PIN, GUEST, OUTPUT, require, revision, sha


def snapshot(check):
    data = json.loads((OUT / "latest.json").read_text())
    population = json.loads((HERE / "population.json").read_text())
    today = datetime.date.today().isoformat()
    require(data["revision"] == revision() and data["date"] == today
            and data["prover_revision"] == PIN and data["gate"]["eligible"] is True
            and data["guest_sha256"] == sha(GUEST.read_bytes())
            and data["gate"]["manifest_sha256"] == population["manifest_sha256"]
            and all(data[k] == v for k, v in json.loads(OUTPUT.read_text()).items()),
            "rerun make evolution-report on the committed signed population")
    archives = sorted((HERE / "reports").glob("*.json"), key=lambda p: p.stem)
    if check:
        require(archives, "run make evolution-report for the initial publication")
        last = json.loads(archives[-1].read_text())
        require({**last, "revision": data["revision"], "date": today} == data,
                "evolution results changed. Run make evolution-report and commit the new snapshot")
        return
    path = HERE / "reports" / (today + ".json")
    path.parent.mkdir(exist_ok=True)
    if archives and json.loads(archives[-1].read_text()) == data:
        print(archives[-1].relative_to(HERE.parent))
        return
    if path.exists():
        suffix = sum(p.stem.startswith(today) for p in archives)
        path = path.with_name(f"{today}-{suffix:04d}.json")
    with path.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    print(path.relative_to(HERE.parent))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    snapshot(parser.parse_args().check)
