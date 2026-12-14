"""Correlate slow Order Details reads with independent database and runtime pauses."""

import argparse
import gzip
import json
import shutil
from collections import defaultdict
from pathlib import Path
from statistics import mean

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.load import (
    Load,
    build_profile,
    bursts,
    concurrent,
    concurrent_summary,
    expected_hosts,
    sensitivity,
)
from cohesive_evals.paired import TRIALS

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "burst"
TAIL = HERE / "tail"
BASELINE = HERE / "io/serial"
CLIENT = HERE / "allocation/Client"
LABELS = ("conventional", "leased", "limited")
PROFILE = Load((32,), 8192, 12, LABELS[1:])


def provenance(root, hosts):
    """Identify the SDK export, timing changes and binaries used by the hosts."""
    files = [
        TAIL / name
        for name in ("TailTiming.cs.in", "program.patch", "sdk.patch", "control.patch")
    ]
    files.extend(
        (SOURCE / "pulse.patch", SOURCE / "client.patch", CLIENT / "Program.cs")
    )
    return {
        "sdk": read_json(root / "sdk.json"),
        "probes": {str(p.relative_to(HERE)): sha(p) for p in files},
        "binaries": {label: host["binaries"] for label, host in hosts.items()},
    }


def intervals(batch, frequency):
    """Find long, GC-free synchronous probes on the active and two idle databases."""
    slow = {}
    for label, rows in batch["signals"].items():
        if not rows:
            raise ValueError("Missing independent signal")
        last = None
        spans = []
        for start, end, gc in rows:
            if (
                end < start
                or gc < 0
                or start > batch["elapsed"]
                or end < 0
                or (last is not None and start < last)
            ):
                raise ValueError("Invalid probe interval")
            last = end
            if not gc and (end - start) * 500 >= frequency:
                spans.append((start, end))
        slow[label] = spans
    if set(slow) != set(LABELS):
        raise ValueError("Unexpected probe source")
    active = slow.pop(batch["label"])
    left, right = slow.values()
    # Require both independent idle probes to be delayed at the same instant.
    both = [
        (max(a, c), min(b, d))
        for a, b in left
        for c, d in right
        if max(a, c) < min(b, d)
    ]
    return active, both


def overlap(start, end, spans):
    """Return the largest contiguous intersection in ticks, or zero."""
    return max(
        (min(end, b) - max(start, a) for a, b in spans if a < end and start < b),
        default=0,
    )


def observations(batch, frequency):
    """Select durations using client timestamps and untangle each server stage."""
    active, idle = intervals(batch, frequency)
    shift = batch["elapsed"] // 2
    shifted = [
        (a + offset, b + offset)
        for a, b in idle
        for offset in (shift, shift - batch["elapsed"])
    ]
    for total, row in zip(batch["ticks"], batch["stages"], strict=True):
        if (
            len(row) != 14
            or min(row[:11]) < 0
            or min(row[12:]) < 0
            or sum(row[:6]) > total
        ):
            raise ValueError("Invalid HTTP timeline")
        start = row[13]
        end = start + total
        if end > batch["elapsed"]:
            raise ValueError("Request outside batch")
        begin = start + sum(row[:3])
        finish = begin + row[3]
        # A circular half-batch shift retains the length of the reader wait and
        # both simultaneous probe delays while breaking their time alignment.
        shared = overlap(begin, finish, idle)
        yield (
            total,
            start,
            *row[:6],
            total - sum(row[:6]),
            row[10],
            row[12],
            overlap(begin, finish, active) * 1000 >= frequency,
            shared * 1000 >= frequency,
            overlap(begin, finish, shifted) * 1000 >= frequency,
            shared,
        )


def describe(samples, frequency):
    """Summarize additive component means and count overlapping independent signals."""
    if not samples:
        return {"count": 0}
    columns = list(zip(*samples, strict=True))
    names = (
        "total",
        "entry",
        "setup",
        "dispatch",
        "reader",
        "rows",
        "finish",
        "delivery",
    )
    durations = [columns[0], *columns[2:9]]
    return {
        "count": len(samples),
        "meanUs": {
            name: mean(values) * 1e6 / frequency
            for name, values in zip(names, durations, strict=True)
        },
        "serverGcMs": mean(columns[9]) / 10000,
        "clientGcMs": mean(columns[10]) / 10000,
        "serverGcOver1ms": sum(v >= 10000 for v in columns[9]),
        "clientGcOver1ms": sum(v >= 10000 for v in columns[10]),
        "active": sum(columns[11]),
        "bothIdle": sum(columns[12]),
        "shifted": sum(columns[13]),
        "meanSharedUs": mean(columns[14]) * 1e6 / frequency,
        "sharedWithoutGc": sum(r[12] and not r[9] and not r[10] for r in samples),
    }


def clusters(events):
    """Count groups of overlapping long requests within a single batch."""
    last = -1
    groups = []
    for point in sorted(events, key=lambda row: row[1]):
        total, start = point[:2]
        if start >= last:
            groups.append({"requests": 0, "bothIdle": 0})
        groups[-1]["requests"] += 1
        groups[-1]["bothIdle"] += int(point[12])
        last = max(last, start + total)
    return groups


def stages(folder):
    """Use a combined p99 per reader and a fixed 10 ms threshold for the burst study."""
    cutoffs = sensitivity(folder, LABELS)["allP99Us"]
    tail = defaultdict(list)
    bursts = defaultdict(list)
    per_trial = {}
    frequency = None
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        if frequency is not None and frequency != data["frequency"]:
            raise ValueError("Clock changed")
        frequency = data["frequency"]
        per_trial[trial] = {name: [] for name in LABELS}
        for batch in data["observations"]:
            name = batch["label"]
            slow = []
            for point in observations(batch, frequency):
                if point[0] * 1e6 / frequency >= cutoffs[name]:
                    tail[name].append(point)
                if point[0] * 100 > frequency:
                    slow.append(point)
            bursts[name].extend(slow)
            per_trial[trial][name].append(clusters(slow))
    return {
        "p99Us": cutoffs,
        "tail": {k: describe(tail[k], frequency) for k in LABELS},
        "over10ms": {k: describe(bursts[k], frequency) for k in LABELS},
        "clusters": per_trial,
    }


SESSIONS = ("leased", "queued24", "queued")
SCHEDULES = {
    "long": Load((32,), 8192, 16, SESSIONS),
    "mixed": Load(rounds=8, sessions=SESSIONS),
}


def session_hosts(serial):
    """Add the intermediate admission limit using the same verified DLLs and SQL."""
    hosts = expected_hosts(serial, "queued")
    return {
        "conventional": hosts["conventional"],
        **{
            name: hosts["leased"] if name == "leased" else hosts["queued"]
            for name in SESSIONS
        },
    }


def usage(folder, hosts, load):
    """Check the measured SQL fan-out against independent slot budgets on each backend."""
    limits = {"leased": 64, "queued24": 24, "queued": 16}
    result = {}
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        result[trial] = {}
        for label, limit in limits.items():
            digest = hosts[label]["before"]["statementSha256"]
            before = {r["pid"]: sum(r["plans"][digest]) for r in data["before"][label]}
            changes = [
                sum(r["plans"][digest]) - before[r["pid"]] for r in data["after"][label]
            ]
            touched = sum(n > 0 for n in changes)
            if (
                not 0 < touched <= min(max(load.levels), limit)
                or min(changes) < 0
                or sum(changes) != data["sessionCalls"][label]
            ):
                raise ValueError("Lease execution outside its slot budget")
            result[trial][label] = {"used": touched, "calls": sum(changes)}
    return result


def reports(folder, hosts, load):
    """Report both limits within the same rounds, retaining the combined 32-client tail."""
    return {
        "summary": concurrent_summary(folder, hosts, load),
        "intermediate": concurrent_summary(folder, hosts, load, candidate="queued24"),
        "sensitivity": sensitivity(folder, tuple(hosts)),
        "bursts": bursts(folder, hosts),
        "usage": usage(folder, hosts, load),
    }


def bench(work, prepared):
    """Compare two admission limits with unrestricted leases at the published revision."""
    hosts = session_hosts(prepared / "results")
    # The fixture selects the policy from the launcher-provided host label.
    conditions = prepared / "conditions"
    if not (conditions / "queued24").exists():
        shutil.copytree(conditions / "queued", conditions / "queued24")
    for name, load in SCHEDULES.items():
        destination = work / name
        destination.mkdir()
        concurrent(prepared, destination, hosts, CLIENT, load)
        folder = destination / "concurrent"
        for report, value in reports(folder, hosts, load).items():
            dump(folder / f"{report}.json", value)


def profile(work, sdk):
    """Build the previous SDK with timing headers, independent probes and an admission control."""
    root = work / "probe"
    root.mkdir()
    hosts = build_profile(
        root, sdk, TAIL, "parallel", BASELINE, LABELS, pool_patch=SOURCE / "pulse.patch"
    )
    destination = work / "profile"
    destination.mkdir()
    concurrent(root, destination, hosts, CLIENT, PROFILE, patch=SOURCE / "client.patch")
    folder = destination / "concurrent"
    dump(folder / "inputs.json", provenance(root, hosts))
    dump(folder / "summary.json", concurrent_summary(folder, hosts, PROFILE))
    dump(folder / "stages.json", stages(folder))


def verify(root):
    """Validate the pinned diagnostic controls and replay every session comparison."""
    folder = root / "profile"
    inputs = read_json(folder / "inputs.json")
    baseline = expected_hosts(BASELINE, "parallel")
    bins = inputs["binaries"]
    if (
        tuple(bins) != LABELS
        or bins["limited"] != bins["leased"]
        or bins["leased"][ADAPTER] == baseline["leased"]["binaries"][ADAPTER]
    ):
        raise ValueError("Mismatched admission controls")
    hosts = {}
    for label, files in bins.items():
        original = baseline["leased" if label == "limited" else label]
        if files["Npgsql.dll"] != original["binaries"]["Npgsql.dll"]:
            raise ValueError("Changed driver")
        hosts[label] = {**original, "binaries": files}
    if inputs != provenance(BASELINE, hosts):
        raise ValueError("Changed timing inputs")
    if concurrent_summary(folder, hosts, PROFILE) != read_json(
        folder / "summary.json"
    ) or stages(folder) != read_json(folder / "stages.json"):
        raise ValueError("Stale diagnostic timings")
    hosts = session_hosts(root / "serial")
    for name, load in SCHEDULES.items():
        for report, value in reports(root / name, hosts, load).items():
            if value != read_json(root / name / f"{report}.json"):
                raise ValueError(f"Stale {name} {report}")


def main():
    """Build fresh probes, use verified serial binaries, or replay saved evidence offline."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sdk", type=Path, help="SDK repository for diagnostic exports")
    mode.add_argument(
        "--prepared",
        type=Path,
        help="Completed --queued workspace for native comparisons",
    )
    args = parser.parse_args()
    root = args.folder.resolve()
    if not args.sdk and not args.prepared:
        verify(root)
        print("Verified independent stall probes and both admission comparisons")
        return
    if root.is_relative_to(HERE.parents[3]):
        parser.error("Choose an external work directory")
    root.mkdir()
    if args.sdk:
        profile(root, args.sdk.resolve())
    else:
        bench(root, args.prepared.resolve())


if __name__ == "__main__":
    main()
