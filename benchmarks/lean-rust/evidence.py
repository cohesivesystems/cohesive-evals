"""Join successful probe reports only when their SDK archive and shared hosts agree."""
import argparse
from pathlib import Path

from common import SDK
from cohesive_evals.evidence import dump, read_json, sha


def summarize(root):
    """Keep observed controls, common provenance and digests of the full local reports."""
    reports = {}
    frames = {}

    def collect(name):
        """Require a successful verifier result and preserve its binary identity."""
        path = root / name / "report.json"
        data = read_json(path)
        if not data["passed"]:
            raise ValueError(f"Unsuccessful probe {name}")
        reports[name] = sha(path)
        item = data["conditions"]
        frames[name] = item.get("build", item)
        return item

    remainder = collect("remainder")
    ranked = collect("hist/inherited")
    history = collect("hist")
    views = [collect(name) for name in ("sync", "async")]
    materialized = collect("mv")
    twelve = collect("wide")
    search = read_json(root / "search.json")
    frames["search"] = search
    reports["search"] = sha(root / "search.json")
    if {frame["sdk"] for frame in frames.values()} != {SDK}:
        raise ValueError("Mixed or unexpected SDK revisions")
    archives = {frame["archive"] for frame in frames.values()}
    if len(archives) != 1 or ranked["artifact"] != history["parent"]:
        raise ValueError("Unexpected SDK archive or ranked checkpoint")
    groups = [("remainder", "hist/inherited", "hist", "search"), ("sync", "async"), ("mv", "wide")]
    for group in groups:
        if len({frames[name]["host"] for name in group}) != 1:
            raise ValueError(f"Mixed binaries within {group}")
    if [view["maintenance"] for view in views] != ["transactional", {"asynchronous": {"bounded": 3000}}]:
        raise ValueError("Missing dispatch mode")
    return dict(sdk=SDK, archive=archives.pop(), reports=reports,
                hosts={name: frame["host"] for name, frame in frames.items()},
                release=[len(remainder[key]) for key in ("releaseBefore", "releaseAfter")],
                cancellation=sum(len(case["checks"]) for case in remainder["scenarios"]),
                eligibility=len(remainder["eligibility"]["checks"]), lifecycle=remainder["retained"],
                ranked=[ranked["ranked_page"], ranked["exclusions"]],
                historical=history["terminal"], recovery=history["fault"],
                dispatch=[view["observations"] for view in views],
                search={name: dict(passed=len(stage["passed"]), detected=stage["detected"])
                        for name, stage in search["stages"].items()},
                materialized=[dict(case=case["condition"], checks=case["checks"]) for case in materialized["cases"]],
                twelve=twelve["cases"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    dump(args.output, summarize(args.root.resolve()))
