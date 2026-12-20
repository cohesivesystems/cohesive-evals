"""Profile PostgreSQL shipping checkpoints and compare uninstrumented SDK revisions."""

import argparse
from collections import Counter
from pathlib import Path

from cohesive_evals import order_recovery as recovery
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS

BASE = "d4326b0c133d44dc364cf9e563159273e75aa376"
CANDIDATE = "c5e8617f63394a596330fa1424b10189ba6e8f25"
STUDIES = {
    "phases": (BASE, "workstation"),
    "before": (BASE, "precise"),
    "after": (CANDIDATE, "precise"),
    "allocation-baseline": (BASE, "workstation"),
    "allocations": (CANDIDATE, "workstation"),
}
READ = ("fetchPages", "materializePages", "verifyPages", "decode", "verifyEncoding")
REFERENCE = ("restore", "providerClock", "mutation", "capture", "encode", "split")
WRITE = ("writePages", "writeRoot")


def checked_phases(call, arm):
    """Validate a complete baseline call and reject intervals outside its wrapper."""
    phases = call["phases"]
    names = tuple(p["name"] for p in phases)
    if arm == "memory":
        if names:
            raise ValueError("PostgreSQL phases in the memory control")
        return ()
    # Initialization can also replay an existing root after a crash.
    fresh = call["kind"] == "initialize" and "fetchPages" not in names
    writes = fresh or "writeRoot" in names
    expected = (
        "openRoot",
        *(() if fresh else READ),
        *REFERENCE,
        *(WRITE if writes else ()),
        "commitTransaction",
    )
    if names != expected or (call["kind"] == "load" and writes):
        raise ValueError("Unexpected checkpoint phase sequence")
    for metric in ("elapsed", "allocated"):
        values = [p[metric] for p in phases]
        if (
            any(type(v) is not int or v < 0 for v in values)
            or sum(values) > call[metric]
        ):
            raise ValueError("Invalid checkpoint phase interval")
    return phases


def phase_summary(probe, folder):
    """Validate all orders and return additive means over timed PostgreSQL orders."""
    manifest = read_json(folder / "inputs.json")
    if manifest["sdk"] != BASE or "environment" in manifest:
        raise ValueError("Unexpected checkpoint profile build")
    storage = probe / "storage"
    patches = (
        probe / "workstation.patch",
        storage / "clock.patch",
        storage / "storage.patch",
    )
    trials = matrix.iter_verified_trials(folder, probe / "matrix", patches, TRIALS[:1])
    ((_, data),) = trials
    recovery.batches(data, 0)
    for call in data["restart"]["calls"]:
        checked_phases(call, "postgres")
    totals = {case: Counter() for case in recovery.SCENARIOS}
    for batch in data["batches"]:
        timed = batch["round"] >= 0 and batch["arm"] == "postgres"
        counts = totals[batch["scenario"]]
        for row in batch["rows"]:
            if timed:
                counts["orders"] += 1
            # One serial worker per database. An unchanged operation leaves the same
            # document for the next call in this order. GC can still evict a decode.
            previous_unchanged = False
            for call in row["calls"]:
                phases = checked_phases(call, batch["arm"])
                if timed:
                    counts["calls"] += 1
                    unchanged = all(p["name"] != "writeRoot" for p in phases)
                    counts["unchanged"] += unchanged
                    counts["repeatReads"] += previous_unchanged
                    for phase in phases:
                        name = phase["name"]
                        counts[name + "Ns"] += phase["elapsed"]
                        counts[name + "Bytes"] += phase["allocated"]
                        if unchanged and name in ("encode", "split"):
                            counts["unchangedPagingNs"] += phase["elapsed"]
                        if previous_unchanged and name in ("decode", "verifyEncoding"):
                            counts["repeatDecodeNs"] += phase["elapsed"]
                    previous_unchanged = unchanged
    return {
        "sdk": BASE,
        "cases": {
            case: {
                "orders": counts["orders"],
                "means": {
                    k: v / counts["orders"] for k, v in counts.items() if k != "orders"
                },
            }
            for case, counts in totals.items()
        },
    }


def summarize(probe, folder, study):
    """Keep the intrusive diagnostic separate from the GC-specific comparison builds."""
    if study == "phases":
        return phase_summary(probe, folder)
    revision, profile = STUDIES[study]
    return recovery.summarize(probe, folder, profile, sdk=revision)


def replay(probe, study):
    """Recompute the saved report from pinned trial inputs, rejecting stale summaries."""
    folder = probe / "storage" / study
    report = summarize(probe, folder, study)
    if report != read_json(folder / "summary.json"):
        raise ValueError(f"Stale checkpoint report for {study}")
    return report


def main():
    """Replay one study offline or collect it in a fresh external directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("study", choices=STUDIES)
    parser.add_argument("--sdk", type=Path)
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    probe = args.probe.resolve()
    if args.sdk is None and args.work is None:
        report = replay(probe, args.study)
    elif args.sdk and args.work and not args.work.resolve().is_relative_to(probe):
        revision, profile = STUDIES[args.study]
        patches = recovery.patches_for(probe, profile)
        storage = probe / "storage"
        diagnostic = args.study == "phases"
        folder = recovery.collect(
            probe,
            args.sdk,
            args.work.resolve(),
            revision,
            patches + ((storage / "clock.patch",) if diagnostic else ()),
            names=TRIALS[:1] if diagnostic else TRIALS,
            sdk_patch=storage / "storage.patch" if diagnostic else None,
        )
        report = summarize(probe, folder, args.study)
        dump(folder / "summary.json", report)
    else:
        parser.error(
            "Collection needs --sdk and a fresh --work directory outside the probe"
        )
    print(
        f"Verified {args.study} on {report['sdk']} for {len(report['cases'])} scenarios"
    )


if __name__ == "__main__":
    main()
