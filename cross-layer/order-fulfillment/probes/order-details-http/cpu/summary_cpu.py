"""Verify workload, host identity and sample schedule before summarizing CPU runs."""

import argparse
from pathlib import Path
from statistics import mean, median

from cohesive_evals.evidence import dump, read_json
from profile_readers import BATCH, KEYS, schedule

from runprobe import LABELS


def summarize(samples, count):
    """Return aggregate CPU and allocations per request and mean batch median latency."""
    if any(
        len(s["ns"]) != count
        or min(s["ns"]) <= 0
        or min(s["ticks"], s["allocated"]) <= 0
        for s in samples
    ):
        raise ValueError("Invalid batch")
    return {
        "cpuUs": mean(s["ticks"] for s in samples) / (10 * count),
        "allocatedBytes": mean(s["allocated"] for s in samples) / count,
        "meanMedianUs": mean(median(s["ns"]) for s in samples) / 1000,
    }


def check_hosts(trial, baseline):
    """Check indexed fixtures and require the same service builds across timing modes."""
    if trial["engine"] != baseline["engine"] or set(trial["hosts"]) != set(LABELS):
        raise ValueError("Host mismatch")
    if trial["hosts"]["direct"] != trial["hosts"]["cohesive"]:
        raise ValueError("Expected identical Cohesive binaries and bindings")
    for label, host in trial["hosts"].items():
        other = baseline["hosts"][label]
        table = "reservations" if label == "conventional" else "cohesive_reservations"
        if host["layout"] != {
            "ddl": f"CREATE INDEX reservations_by_order ON public.{table} USING btree (order_id)",
            "reservations": 35805,
            "parents": 4102,
        }:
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
