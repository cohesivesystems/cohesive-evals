"""Measure Web JSON versus streaming DTOs and conventional C# on the indexed fixture."""

import argparse
from pathlib import Path
from statistics import mean, median

from cohesive_evals.evidence import dump, read_json
from measure import KEYS, run

from runprobe import COUNTS, LABELS, TIMED


def validate_controls(root, trial):
    """Require identical Cohesive binaries, fixtures and wire protocol, including SQL."""
    hosts = trial["hosts"]
    direct = hosts["direct"]
    if direct != hosts["cohesive"] or set(hosts) != set(LABELS):
        raise ValueError("Mismatched Cohesive hosts")
    for host in hosts.values():
        if (
            host["version"] != direct["version"]
            or host["layout"]["reservations"] != 35805
            or host["layout"]["parents"] != 4102
            or host["trace"]["executes"] != 1
        ):
            raise ValueError("Unexpected database or query")
    guard = read_json(root / "guard/checked.json")
    bounds = read_json(root / "boundaries/checked.json")
    if (
        guard["adapterSha256"] != direct["binaries"]["Cohesive.Adapters.Postgres.dll"]
        or set(guard["noFallback"]) != {"missing", *COUNTS}
        or bounds["labels"] != list(LABELS)
        or bounds["version"] != direct["version"]
    ):
        raise ValueError("Reader checks did not match")
    for name in ("details", "availability"):
        for size, status in ((1000000, 200), (1000001, 422)):
            if bounds["observations"][f"bytes-{name}-{size}"]["status"] != status:
                raise ValueError("Wrong response boundary")


def report(root):
    """Recompute each case from process-wide allocation batches and paired HTTP medians."""
    baseline = read_json(root / "prepared.json")
    validate_controls(root, baseline)
    allocations = read_json(root / "allocations/checked.json")
    if (
        allocations["callsPerBatch"] != 100
        or allocations["seedSha256"] != baseline["seed"]
        or allocations["database"] != baseline["hosts"]["direct"]["version"]
    ):
        raise ValueError("Different allocation fixture")
    result = {"allocatedBytes": {}}
    for key in TIMED:
        sizes = {}
        for label in ("cohesive", "direct"):
            batches = allocations["batchBytes"][label][key]
            if len(batches) != 5 or min(batches) <= 0:
                raise ValueError("Missing allocation batches")
            sizes[label] = median(batches) / 100
        if sizes != allocations["medianBytesPerRead"][key]:
            raise ValueError("Invalid allocation summary")
        result["allocatedBytes"][key] = sizes
    for mode in ("prepared", "default"):
        trial = read_json(root / f"{mode}.json")
        if (
            trial["hosts"] != baseline["hosts"]
            or trial["seed"] != baseline["seed"]
            or trial["prepared"] != (mode == "prepared")
            or len(trial["blocks"]) != 4
        ):
            raise ValueError("Inconsistent trials")
        result[mode] = {}
        for key in KEYS:
            times = {label: [] for label in LABELS}
            for block in trial["blocks"]:
                for label in LABELS:
                    plan = block["plans"][label][key]["Plan"]
                    if (
                        block["mode"] != "index"
                        or plan["Actual Rows"] != COUNTS[key]
                        or "reservations_by_order" not in str(plan)
                    ):
                        raise ValueError("Unexpected plan")
                    batches = [
                        s["ns"]
                        for s in block["samples"]
                        if s["key"] == key and s["label"] == label
                    ]
                    if len(batches) != 6 or any(
                        len(batch) != 30 or min(batch) <= 0 for batch in batches
                    ):
                        raise ValueError("Unexpected batch sizes")
                    times[label].extend(median(b) / 1000 for b in batches)
            result[mode][key] = {
                "microseconds": {k: mean(v) for k, v in times.items()},
                "winsAgainstDto": sum(
                    a < b
                    for a, b in zip(times["direct"], times["cohesive"], strict=True)
                ),
            }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--summarize", action="store_true")
    parser.add_argument(
        "--steady", action="store_true", help="Use 3,000 initial warmup calls per host"
    )
    args = parser.parse_args()
    root = Path.cwd()
    if args.verify:
        if report(args.verify) != read_json(args.verify / "summary.json"):
            raise ValueError("Summary mismatch")
    elif args.summarize:
        dump(root / "summary.json", report(root))
    else:
        for label in ("cohesive", "direct"):
            folder = (
                root
                / "conditions"
                / label
                / "src/Fulfillment.Application/bin/Release/net10.0"
            )
            if (folder / "dto-control").exists() != (label == "cohesive"):
                raise ValueError("Invalid DTO control")
        reference = {}
        for prepared in (True, False):
            name = "prepared" if prepared else "default"
            warmup = 3000 if args.steady else 120
            trial = run(
                root, prepared, reference, LABELS, ("index",) * 4, initial_warmup=warmup
            )
            trial["initialWarmup"] = warmup
            validate_controls(root, trial)
            dump(root / f"{name}.json", trial)
