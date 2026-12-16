"""Verify workload, host identity and sample schedule before summarizing CPU runs."""

import argparse
from pathlib import Path

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details.experiments import KEYS, LABELS
from cohesive_evals.order_details.fixture import indexed_layout
from cohesive_evals.order_details.sampling import BATCH, schedule
from cohesive_evals.paired import summarize


def check_hosts(trial, baseline):
    """Check indexed fixtures and require the same service builds across timing modes."""
    if trial["engine"] != baseline["engine"] or set(trial["hosts"]) != set(LABELS):
        raise ValueError("Host mismatch")
    if trial["hosts"]["direct"] != trial["hosts"]["cohesive"]:
        raise ValueError("Expected identical Cohesive binaries and bindings")
    for label, host in trial["hosts"].items():
        other = baseline["hosts"][label]
        if host["layout"] != indexed_layout(label):
            raise ValueError("Wrong layout")
        if any(host[k] != other[k] for k in ("seed", "binaries", "version")) or any(
            host[k] != baseline["hosts"]["direct"][k] for k in ("seed", "version")
        ):
            raise ValueError("Inconsistent input or host")
        if trial["engine"] == "pglite":
            protocol = host["protocol"]
            if protocol["executes"] != 1 or len(protocol["statements"]) != int(
                not trial["prepared"]
            ):
                raise ValueError("Unexpected preparation mode")


def report(root):
    """Recompute the three-host comparison, two-host diagnostic and inclusive stack counts."""
    base = read_json(root / "prepared.json")
    data = {"engine": base["engine"]}
    for mode in ("default", "prepared"):
        trial = read_json(root / f"{mode}.json")
        check_hosts(trial, base)
        records = trial["samples"]
        if trial["prepared"] != (mode == "prepared") or [
            (s["label"], s["key"]) for s in records
        ] != list(schedule()):
            raise ValueError("Bad crossover order")
        data[mode] = {
            key: {
                label: summarize(
                    [s for s in records if (s["label"], s["key"]) == (label, key)],
                    BATCH,
                )
                for label in LABELS
            }
            for key in KEYS
        }
    cost = read_json(root / "parent.json")
    plain = cost["hosts"]["conventional"]
    extra = cost["hosts"]["recheck"]
    app = "Fulfillment.Application.dll"
    if (
        plain != base["hosts"]["conventional"]
        or cost["engine"] != base["engine"]
        or plain["binaries"][app] == extra["binaries"][app]
        or {**extra, "binaries": {**extra["binaries"], app: plain["binaries"][app]}}
        != plain
    ):
        raise ValueError("Parent control changed more than the app")
    labels = ("conventional", "recheck")
    if [s["label"] for s in cost["samples"]] != [
        l for i in range(16) for l in (labels if i % 2 else labels[::-1])
    ]:
        raise ValueError("Invalid parent experiment")
    data["parent"] = {
        l: summarize([s for s in cost["samples"] if s["label"] == l], 500)
        for l in labels
    }
    data["stacks"] = {}
    for label in LABELS:
        if read_json(root / "stacks" / f"{label}.json") != base["hosts"][label]:
            raise ValueError("Stack host mismatch")
        profile = read_json(root / "stacks" / f"{label}-samples.json")
        if (
            profile["managed"] <= 0
            or profile["durationMs"] <= 0
            or max(profile["inclusive"].values()) > profile["managed"]
        ):
            raise ValueError("Invalid trace")
        data["stacks"][label] = {
            "managed": profile["managed"],
            "unresolvedLeaves": profile["topLeaves"].get("<unknown>", 0),
            **profile["inclusive"],
        }
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    path = args.root / "summary.json"
    summary = report(args.root)
    if args.verify:
        if summary != read_json(path):
            raise ValueError("Report does not match raw data")
    else:
        dump(path, summary)
