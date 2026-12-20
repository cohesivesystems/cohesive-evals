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
VALIDATED = "3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2"
COMMIT_PROFILES = ("commits", "commit-repeat")
STUDIES = {
    "commits": (CANDIDATE, "workstation"),
    "commit-repeat": (VALIDATED, "workstation"),
    "validated": (VALIDATED, "precise"),
    "validated-allocations": (VALIDATED, "workstation"),
    "phases": (BASE, "workstation"),
    "before": (BASE, "precise"),
    "after": (CANDIDATE, "precise"),
    "allocation-baseline": (BASE, "workstation"),
    "allocations": (CANDIDATE, "workstation"),
}
READ = ("fetchPages", "materializePages", "verifyPages", "decode", "verifyEncoding")
REFERENCE = ("restore", "providerClock", "mutation", "capture", "encode", "split")
WRITE = ("writePages", "writeRoot")


REFERENCE_COMMIT = (
    "preconditions",
    "identity",
    "continuation",
    "control",
    "activations",
    "operations",
    "inbox",
    "emissions",
    "durableOperations",
    "closure",
    "localMutations",
    "receipt",
    "publish",
)
POSTGRES_COMMIT = (
    "readRootAndPages",
    "restoreAndClock",
    *REFERENCE_COMMIT,
    "capture",
    "page",
    *WRITE,
    "finish",
)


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
    return checked_intervals(call)


def checked_intervals(call):
    """Require integer durations and allocations contained in the measured store call."""
    phases = call["phases"]
    for metric in ("elapsed", "allocated"):
        values = [p[metric] for p in phases]
        if (
            any(type(v) is not int or v < 0 for v in values)
            or sum(values) > call[metric]
        ):
            raise ValueError("Invalid checkpoint phase interval")
    return phases


def instrumentation(probe, study):
    """Use the same commit clocks for both revisions, separate from the earlier paging clocks."""
    storage = probe / "storage"
    if study in COMMIT_PROFILES:
        return storage / "commits"
    if study == "phases":
        return storage
    return None


def diagnostic_trial(probe, folder, study):
    """Check revision, overlays, quiet-host CPU samples, effects and restart before profiling."""
    revision, profile = STUDIES[study]
    manifest = read_json(folder / "inputs.json")
    if manifest["sdk"] != revision or "environment" in manifest:
        raise ValueError("Unexpected checkpoint profile build")
    clocks = instrumentation(probe, study)
    patches = recovery.patches_for(probe, profile) + (
        clocks / "clock.patch",
        clocks / "storage.patch",
    )
    trials = matrix.iter_verified_trials(folder, probe / "matrix", patches, TRIALS[:1])
    ((_, data),) = trials
    recovery.batches(data, 0)
    return data


def checked_commit(call, arm):
    """Reject missing successor checks, missing persistence or phases outside a commit."""
    expected = ()
    if call["kind"] == "commit":
        expected = (
            POSTGRES_COMMIT if arm == "postgres" else (*REFERENCE_COMMIT, "finish")
        )
    if tuple(p["name"] for p in call["phases"]) != expected:
        raise ValueError("Unexpected commit phase sequence")
    return checked_intervals(call)


def commit_summary(data, revision):
    """Attribute per-order commit costs to each provider, excluding warmups and recovery."""
    for call in data["restart"]["calls"]:
        checked_commit(call, "postgres")
    totals = {
        case: {arm: Counter() for arm in recovery.ARMS} for case in recovery.SCENARIOS
    }
    for batch in data["batches"]:
        arm = batch["arm"]
        counts = totals[batch["scenario"]][arm]
        for row in batch["rows"]:
            if batch["round"] >= 0:
                counts["orders"] += 1
            for call in row["calls"]:
                phases = checked_commit(call, arm)
                if batch["round"] < 0 or not phases:
                    continue
                counts["commits"] += 1
                for phase in phases:
                    counts[phase["name"] + "Ns"] += phase["elapsed"]
                    counts[phase["name"] + "Bytes"] += phase["allocated"]
    return {
        "sdk": revision,
        "cases": {
            case: {arm: per_order(counts) for arm, counts in arms.items()}
            for case, arms in totals.items()
        },
    }


def per_order(counts):
    """Divide additive phase totals by timed orders to keep intervals comparable."""
    return {
        "orders": counts["orders"],
        "means": {k: v / counts["orders"] for k, v in counts.items() if k != "orders"},
    }


def phase_summary(data):
    """Validate all calls and return additive means over timed PostgreSQL orders."""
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
        "cases": {case: per_order(counts) for case, counts in totals.items()},
    }


def summarize(probe, folder, study):
    """Keep the intrusive diagnostic separate from the GC-specific comparison builds."""
    revision, profile = STUDIES[study]
    if study == "phases":
        return phase_summary(diagnostic_trial(probe, folder, study))
    if study in COMMIT_PROFILES:
        return commit_summary(diagnostic_trial(probe, folder, study), revision)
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
        clocks = instrumentation(probe, args.study)
        folder = recovery.collect(
            probe,
            args.sdk,
            args.work.resolve(),
            revision,
            patches + ((clocks / "clock.patch",) if clocks else ()),
            names=TRIALS[:1] if clocks else TRIALS,
            sdk_patch=clocks / "storage.patch" if clocks else None,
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
