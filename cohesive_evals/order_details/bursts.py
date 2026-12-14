"""Correlate slow Order Details reads with independent database and runtime pauses."""

import shutil
from collections import defaultdict
from statistics import mean
from typing import NamedTuple

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import (
    ADAPTER,
    Comparison,
    concurrent_studies,
)
from cohesive_evals.order_details.load import (
    Load,
    bursts,
    concurrent,
    concurrent_summary,
    expected_hosts,
    read_trials,
    sensitivity,
)

ROUTE_PROFILE = concurrent_studies(Comparison.ROUTING)["profile"]
LABELS = ROUTE_PROFILE.labels
PROFILE = ROUTE_PROFILE.load


def provenance(app, root, hosts):
    """Identify the SDK export, timing changes and binaries used by the hosts."""
    files = [
        app / "tail" / name
        for name in ("TailTiming.cs.in", "program.patch", "sdk.patch", "control.patch")
    ]
    files.extend(
        (
            app / "burst/pulse.patch",
            app / ROUTE_PROFILE.client_patch,
            app / "allocation/Client/Program.cs",
        )
    )
    return {
        "sdk": read_json(root / "sdk.json"),
        "probes": {str(p.relative_to(app)): sha(p) for p in files},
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


class Stage(NamedTuple):
    """Decode the original client array once in TailTiming header order."""

    entry: int
    setup: int
    dispatch: int
    reader: int
    rows: int
    finish: int
    pending: int
    workers: int
    switched: int
    synchronous: int
    server_gc: int
    worker_delay: int
    client_gc: int
    start: int

    @property
    def reader_start(self):
        """Return the start of the asynchronous wait relative to batch start."""
        return self.start + self.entry + self.setup + self.dispatch

    @property
    def reader_end(self):
        """Return the resumption timestamp relative to batch start."""
        return self.reader_start + self.reader


def decode(row):
    """Reject incomplete or negative timings except the signed worker handoff."""
    try:
        stage = Stage(**row) if isinstance(row, dict) else Stage(*row)
    except TypeError as error:
        raise ValueError("Invalid burst fields") from error
    # An outstanding work item reports the negative elapsed time since enqueue.
    if (
        any(type(v) is not int for v in stage)
        or min(stage._replace(worker_delay=0)) < 0
    ):
        raise ValueError("Invalid HTTP timeline")
    return stage


class Observation(NamedTuple):
    """Relate a timed request to the independent PostgreSQL probe intervals."""

    total: int
    stage: Stage
    active: bool
    both_idle: bool
    shifted: bool
    shared: int

    @property
    def delivery(self):
        """Return the request duration left after server processing."""
        return (
            self.stage.start
            + self.total
            - self.stage.reader_end
            - self.stage.rows
            - self.stage.finish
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
        stage = decode(row)
        if stage.start + total > batch["elapsed"]:
            raise ValueError("Request outside batch")
        begin, finish = stage.reader_start, stage.reader_end
        # A circular half-batch shift retains the length of the reader wait and
        # both simultaneous probe delays while breaking their time alignment.
        shared = overlap(begin, finish, idle)
        point = Observation(
            total=total,
            stage=stage,
            active=overlap(begin, finish, active) * 1000 >= frequency,
            both_idle=shared * 1000 >= frequency,
            shifted=overlap(begin, finish, shifted) * 1000 >= frequency,
            shared=shared,
        )
        if point.delivery < 0:
            raise ValueError("Invalid HTTP timeline")
        yield point


def describe(samples, frequency):
    """Summarize additive component means and count overlapping independent signals."""
    if not samples:
        return {"count": 0}

    def micros(values):
        """Convert mean stopwatch ticks to microseconds."""
        return mean(values) * 1e6 / frequency

    rows = [point.stage for point in samples]
    return {
        "count": len(samples),
        "meanUs": {
            "total": micros(p.total for p in samples),
            "entry": micros(s.entry for s in rows),
            "setup": micros(s.setup for s in rows),
            "dispatch": micros(s.dispatch for s in rows),
            "reader": micros(s.reader for s in rows),
            "rows": micros(s.rows for s in rows),
            "finish": micros(s.finish for s in rows),
            "delivery": micros(p.delivery for p in samples),
        },
        "serverGcMs": mean(s.server_gc for s in rows) / 10000,
        "clientGcMs": mean(s.client_gc for s in rows) / 10000,
        "serverGcOver1ms": sum(s.server_gc >= 10000 for s in rows),
        "clientGcOver1ms": sum(s.client_gc >= 10000 for s in rows),
        "active": sum(p.active for p in samples),
        "bothIdle": sum(p.both_idle for p in samples),
        "shifted": sum(p.shifted for p in samples),
        "meanSharedUs": micros(p.shared for p in samples),
        "sharedWithoutGc": sum(
            p.both_idle and not p.stage.server_gc and not p.stage.client_gc
            for p in samples
        ),
    }


def clusters(events):
    """Count groups of overlapping long requests within a single batch."""
    last = -1
    groups = []
    for point in sorted(events, key=lambda row: row.stage.start):
        start = point.stage.start
        if start >= last:
            groups.append({"requests": 0, "bothIdle": 0})
        groups[-1]["requests"] += 1
        groups[-1]["bothIdle"] += int(point.both_idle)
        last = max(last, start + point.total)
    return groups


def stages(trials, cutoffs):
    """Use a combined p99 per reader and a fixed 10 ms threshold for the burst study."""
    tail = defaultdict(list)
    bursts = defaultdict(list)
    per_trial = {}
    frequency = None
    for trial, data in trials.items():
        if frequency is not None and frequency != data["frequency"]:
            raise ValueError("Clock changed")
        frequency = data["frequency"]
        per_trial[trial] = {name: [] for name in LABELS}
        for batch in data["observations"]:
            name = batch["label"]
            slow = []
            for point in observations(batch, frequency):
                if point.total * 1e6 / frequency >= cutoffs[name]:
                    tail[name].append(point)
                if point.total * 100 > frequency:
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


def usage(trials, hosts, load):
    """Check the measured SQL fan-out against independent slot budgets on each backend."""
    limits = {"leased": 64, "queued24": 24, "queued": 16}
    result = {}
    for trial, data in trials.items():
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
    trials = read_trials(folder)
    return {
        "summary": concurrent_summary(trials, hosts, load),
        "intermediate": concurrent_summary(trials, hosts, load, candidate="queued24"),
        "sensitivity": sensitivity(trials, tuple(hosts)),
        "bursts": bursts(trials, hosts),
        "usage": usage(trials, hosts, load),
    }


def bench(app, work, prepared):
    """Compare two admission limits with unrestricted leases at the published revision."""
    hosts = session_hosts(prepared / "results")
    # The fixture selects the policy from the launcher-provided host label.
    conditions = prepared / "conditions"
    if not (conditions / "queued24").exists():
        shutil.copytree(conditions / "queued", conditions / "queued24")
    for name, load in SCHEDULES.items():
        destination = work / name
        destination.mkdir()
        concurrent(prepared, destination, hosts, app / "allocation/Client", load)
        folder = destination / "concurrent"
        for report, value in reports(folder, hosts, load).items():
            dump(folder / f"{report}.json", value)


def profile(app, work, build_probes):
    """Build the previous SDK with timing headers, independent probes and an admission control."""
    root = work / "probe"
    hosts = build_probes(root)
    destination = work / "profile"
    destination.mkdir()
    concurrent(
        root,
        destination,
        hosts,
        app / "allocation/Client",
        PROFILE,
        patch=app / ROUTE_PROFILE.client_patch,
    )
    folder = destination / "concurrent"
    dump(folder / "inputs.json", provenance(app, root, hosts))
    for key, value in signal_reports(folder, hosts).items():
        dump(folder / f"{key}.json", value)


def signal_reports(folder, hosts):
    """Reuse the same validated samples for percentile cutoffs and stall analysis."""
    trials = read_trials(folder)
    return {
        "summary": concurrent_summary(trials, hosts, PROFILE),
        "stages": stages(trials, sensitivity(trials, LABELS)["allP99Us"]),
    }


def diagnostic_hosts(app, folder):
    """Check the instrumented builds against the pinned SDK and probe sources."""
    inputs = read_json(folder / "inputs.json")
    baseline = expected_hosts(app / "io/serial", "parallel")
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
    if inputs != provenance(app, app / "io/serial", hosts):
        raise ValueError("Changed timing inputs")
    return hosts


def verify(app, root):
    """Validate the pinned diagnostic controls and replay every session comparison."""
    folder = root / "profile"
    hosts = diagnostic_hosts(app, folder)
    for key, value in signal_reports(folder, hosts).items():
        if read_json(folder / f"{key}.json") != value:
            raise ValueError("Stale diagnostic timings")
    hosts = session_hosts(root / "serial")
    for name, load in SCHEDULES.items():
        for report, value in reports(root / name, hosts, load).items():
            if value != read_json(root / name / f"{report}.json"):
                raise ValueError(f"Stale {name} {report}")
