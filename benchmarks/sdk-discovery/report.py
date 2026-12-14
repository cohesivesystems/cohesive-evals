"""Summarize reviewed discovery sessions without inferring adoption from symbol mentions."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from cohesive_evals.evidence import read_json, sha

EXCLUDED = {"unsupported", "setup", "controller-error"}


def adjudicate(folder, result):
    """Require source-bound evidence for passing solutions, leaving missing reviews unresolved."""
    if result["status"] != "passed":
        return False
    if result["sourceSha256"] != sha(folder / "work/Solution.cs"):
        raise ValueError(f"Submission changed in {folder}")
    path = folder / "review.json"
    if not path.exists():
        return None
    review = read_json(path)
    if (review["sourceSha256"] != result["sourceSha256"] or type(review["native"]) is not bool
            or not review["evidence"].strip() or not review["reviewer"].strip()):
        raise ValueError(f"Invalid review in {folder}")
    return review["native"]


def summarize(outputs):
    """Group unique comparable trials, preserving setup counts and incomplete adoption reviews."""
    groups = defaultdict(list)
    seen = set()
    pins = set()
    settings = {}
    for folder in outputs:
        result = read_json(folder / "result.json")
        if result["id"] in seen:
            raise ValueError(f"Duplicate trial {result['id']}")
        seen.add(result["id"])
        if result["status"] not in EXCLUDED:
            pins.add(result["inputs"])
            model = result["model"]
            design = (result.get("controller"), result.get("effort"), result.get("budget"), result.get("seed"))
            if settings.setdefault(model, design) != design:
                raise ValueError(f"Mixed trial settings for {model}")
        groups[result["model"], result["arm"]].append((folder, result))
    if len(pins) > 1:
        raise ValueError("Mixed SDK fixtures")
    rows = []
    for (model, arm), group in sorted(groups.items()):
        eligible = [(f, r) for f, r in group if r["status"] not in EXCLUDED]
        adopted = [adjudicate(f, r) for f, r in eligible]
        usages = [r["session"]["usage"] for _, r in eligible if r["session"]["usage"]]
        tokens = [u["totalTokens"] for u in usages]
        measured = [r for _, r in eligible if "productionLoc" in r]
        rows.append(dict(model=model, arm=arm, statuses=dict(Counter(r["status"] for _, r in group)),
            eligible=len(eligible), passed=sum(r["status"] == "passed" for _, r in eligible),
            pending=adopted.count(None), correctNative=adopted.count(True),
            correctNativeRate=adopted.count(True) / len(eligible) if eligible and None not in adopted else None,
            metered=len(tokens), medianGrossTokens=median(tokens) if tokens else None,
            medianProductionLoc=median(r["productionLoc"] for r in measured) if measured else None,
            medianTestLoc=median(r["testLoc"] for r in measured) if measured else None))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("outputs", type=Path, nargs="+")
    print(json.dumps(summarize(parser.parse_args().outputs), indent=2))
