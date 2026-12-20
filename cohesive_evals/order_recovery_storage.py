"""Profile PostgreSQL shipping checkpoints and compare uninstrumented SDK revisions."""

import argparse
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from cohesive_evals import order_recovery as recovery
from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import matrix
from cohesive_evals.paired import TRIALS

BASE = "d4326b0c133d44dc364cf9e563159273e75aa376"
CANDIDATE = "c5e8617f63394a596330fa1424b10189ba6e8f25"
VALIDATED = "3e3507b816ef3e58b8e6ab84c7a2b41fb89a36d2"
PERSISTED = "dfb1451d38830ae07ffac2b3084b896e5f3567d6"
PAGE_STATS = (
    "-c",
    "shared_preload_libraries=pg_stat_statements",
    "-c",
    "pg_stat_statements.track_planning=on",
)


@dataclass(frozen=True)
class Study:
    """Pin a build, optional instrumentation and the PostgreSQL settings it needs."""

    revision: str
    profile: str = "precise"
    clocks: str | None = None
    overlay: str = "storage.patch"
    server: tuple[str, ...] = ()
    provision: bool = False
    batch_limit: int = 1

    def patches(self, probe):
        """Return client overlays and an optional SDK overlay in application order."""
        driver = recovery.patches_for(probe, self.profile)
        if self.clocks is None:
            return driver, None
        path = probe / "storage" / self.clocks
        if self.provision:
            driver += (path / "provision.patch",)
        return driver + (path / "clock.patch",), path / self.overlay


STUDIES = {
    "pages": Study(VALIDATED, "workstation", "pages", "pages.patch", PAGE_STATS),
    "toast": Study(
        VALIDATED,
        "workstation",
        "pages",
        "toast.patch",
        PAGE_STATS + ("-c", "default_toast_compression=lz4"),
    ),
    "anchors": Study(VALIDATED, "workstation", "pages", "anchors.patch", PAGE_STATS),
    "pages-repeat": Study(
        PERSISTED,
        "workstation",
        "pages",
        "pages-repeat.patch",
        PAGE_STATS,
        batch_limit=16,
    ),
    "existing": Study(
        PERSISTED,
        "workstation",
        "pages",
        "pages-repeat.patch",
        PAGE_STATS,
        provision=True,
        batch_limit=16,
    ),
    "persisted": Study(PERSISTED),
    "persisted-allocations": Study(PERSISTED, "workstation"),
    "commits": Study(CANDIDATE, "workstation", "commits"),
    "commit-repeat": Study(VALIDATED, "workstation", "commits"),
    "validated": Study(VALIDATED),
    "validated-allocations": Study(VALIDATED, "workstation"),
    "phases": Study(BASE, "workstation", "."),
    "before": Study(BASE),
    "after": Study(CANDIDATE),
    "allocation-baseline": Study(BASE, "workstation"),
    "allocations": Study(CANDIDATE, "workstation"),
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


def diagnostic_trial(probe, folder, study):
    """Check revision, overlays, quiet-host CPU samples, effects and restart before profiling."""
    spec = STUDIES[study]
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sdk"] != spec.revision
        or "environment" in manifest
        or manifest.get("serverArgs", []) != list(spec.server)
    ):
        raise ValueError("Unexpected checkpoint profile build or server arguments")
    driver, overlay = spec.patches(probe)
    patches = driver + (overlay,)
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


def checked_pages(row, arm, *, batch_limit):
    """Reconcile the client page counts with the isolated server's statement statistics."""
    totals = Counter()
    for call in row["calls"]:
        sample = call["pages"]
        if sample is None:
            if arm == "postgres" and call["kind"] in ("commit", "renew"):
                raise ValueError("Missing page persistence sample")
            continue
        if arm != "postgres" or call["kind"] not in (
            "initialize",
            "commit",
            "renew",
            "acquire",
        ):
            raise ValueError("Unexpected page persistence sample")
        if sample.keys() != {
            "unique",
            "retained",
            "missing",
            "bytes",
            "submissions",
            "lookup",
            "build",
            "submit",
            "total",
        } or any(type(v) is not int or v < 0 for v in sample.values()):
            raise ValueError("Invalid page counter")
        missing = sample["missing"]
        if (
            sample["unique"] != sample["retained"] + missing
            or not missing <= sample["bytes"] <= missing * 65536
            or sample["submissions"] != (missing + batch_limit - 1) // batch_limit
            or not sum(sample[k] for k in ("lookup", "build", "submit"))
            <= sample["total"]
            <= call["elapsed"]
        ):
            raise ValueError("Inconsistent page count or duration")
        totals["persists"] += 1
        totals.update(sample)

    statements = row["pageStatements"]
    if arm == "memory":
        if statements:
            raise ValueError("Unexpected database work in memory control")
        return totals

    by_kind = {entry["sql"].partition(" ")[0].lower(): entry for entry in statements}
    if len(statements) != 2 or set(by_kind) != {"insert", "select"}:
        raise ValueError("Missing PostgreSQL page statements")
    for prefix, calls, rows in (
        ("insert", totals["missing"], totals["missing"]),
        ("select", totals["persists"], totals["retained"]),
    ):
        statement = by_kind[prefix]
        if (
            type(statement["calls"]) is not int
            or type(statement["rows"]) is not int
            or '"cohesive"."process_durable_stores_pages"' not in statement["sql"]
            or statement["calls"] != calls
            or statement["rows"] != rows
        ):
            raise ValueError("Page statement counts disagree with worker")
        for metric in ("planMs", "executeMs", "walBytes"):
            value = statement[metric]
            if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
                raise ValueError("Invalid page statement metric")
            totals[prefix + metric[0].upper() + metric[1:]] += value
    return totals


def page_summary(data, revision, batch_limit):
    """Check all page writes and average the timed PostgreSQL intervals per order."""
    checked_pages(data["restart"], "postgres", batch_limit=batch_limit)
    totals = {case: Counter() for case in recovery.SCENARIOS}
    for batch in data["batches"]:
        for row in batch["rows"]:
            counts = checked_pages(row, batch["arm"], batch_limit=batch_limit)
            if batch["round"] >= 0 and batch["arm"] == "postgres":
                counts["orders"] += 1
                totals[batch["scenario"]].update(counts)
    return {
        "sdk": revision,
        "cases": {case: per_order(counts) for case, counts in totals.items()},
    }


def summarize(probe, folder, study):
    """Keep diagnostic phase attribution separate from uninstrumented measurements."""
    spec = STUDIES[study]
    if not spec.clocks:
        if "serverArgs" in read_json(folder / "inputs.json"):
            raise ValueError(
                "Unexpected server arguments in timing or allocation control"
            )
        return recovery.summarize(probe, folder, spec.profile, sdk=spec.revision)
    data = diagnostic_trial(probe, folder, study)
    if spec.clocks == "pages":
        return page_summary(data, spec.revision, spec.batch_limit)
    if spec.clocks == "commits":
        return commit_summary(data, spec.revision)
    return phase_summary(data)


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
        spec = STUDIES[args.study]
        patches, overlay = spec.patches(probe)
        folder = recovery.collect(
            probe,
            args.sdk,
            args.work.resolve(),
            spec.revision,
            patches,
            names=TRIALS[:1] if overlay else TRIALS,
            sdk_patch=overlay,
            server_args=spec.server,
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
