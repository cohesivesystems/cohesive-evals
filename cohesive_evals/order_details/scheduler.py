"""Compare a macOS load client with Linux loopback on one Docker Desktop VM."""

import select
import subprocess
import time
from bisect import bisect_left, bisect_right
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import pairwise
from math import ceil
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json
from cohesive_evals.order_details import dispatch, load, tails
from cohesive_evals.order_details.placement import HOST, Linux
from cohesive_evals.order_details.timing import decode
from cohesive_evals.paired import compare
from cohesive_evals.runtime import capture

GAP = 5_000_000
PLACEMENTS = {"mac": ("mac", 0), "linux": ("linux", 0)}
# The second block checks a common rate below Mac saturation. Keep the
# original 24k trials intact, including every missed target.
PACED = (
    {"linux-capped": ("linux", 24_000), "mac-capped": ("mac", 24_000), **PLACEMENTS},
    {"linux-18k": ("linux", 18_000), "mac-18k": ("mac", 18_000)},
)


def arrival_metrics(batch, frequency, rate):
    """Verify unique arrival slots and separate admission delay from HTTP duration."""
    ticks = batch["ticks"]
    slots = batch["slots"]
    if (
        not slots
        or any(type(slot) is not int for slot in slots)
        or sorted(slots) != list(range(len(ticks)))
    ):
        raise ValueError("Missing or duplicate arrival slots")
    delays = []
    for slot, row in zip(slots, batch["stages"], strict=True):
        delay = decode(dispatch.Stage, row).start - slot * frequency // rate
        if delay < 0:
            raise ValueError("Request began before its scheduled arrival")
        delays.append(delay)
    completed = [d + t for d, t in zip(delays, ticks, strict=True)]
    return {
        "requestsPerSecond": len(ticks) * frequency / batch["elapsed"],
        "meanInFlight": sum(ticks) / batch["elapsed"],
        "lateBy1ms": sum(d * 1000 >= frequency for d in delays),
        "httpP99Us": load.percentile(ticks) * 1e6 / frequency,
        "startDelayP99Us": load.percentile(delays) * 1e6 / frequency,
        "scheduledP99Us": load.percentile(completed) * 1e6 / frequency,
    }


def pacing(trials, study, rate):
    """Reject mixed rate settings and retain all rounds, including missed targets."""
    batches = {label: [] for label in study.labels}
    for data in trials.values():
        if data.get("rate") != rate:
            raise ValueError("Wrong arrival rate")
        for batch in data["observations"]:
            if rate:
                batches[batch["label"]].append(
                    arrival_metrics(batch, data["frequency"], rate)
                )
            elif batch.get("slots") is not None:
                raise ValueError("Unexpected arrival slots")
    if not rate:
        return None

    def on_target(row):
        """Use achieved batch throughput to flag capacity misses on either reader."""
        return abs(row["requestsPerSecond"] - rate) <= 0.02 * rate

    summary = {}
    for label, rows in batches.items():
        rates = [row["requestsPerSecond"] for row in rows]
        summary[label] = {
            "median": {key: median(row[key] for row in rows) for key in rows[0]},
            "withinTwoPercent": sum(map(on_target, rows)),
            "minRate": min(rates),
            "maxRate": max(rates),
        }
        if label != study.candidate:
            # Outcome-dependent selection is only a sensitivity check. Keep the
            # all-round comparison in summary.json regardless of rate misses.
            pairs = [
                (new["httpP99Us"], old["httpP99Us"])
                for new, old in zip(batches[study.candidate], rows, strict=True)
                if on_target(new) and on_target(old)
            ]
            summary[label]["onTargetHttp"] = (
                compare(*zip(*pairs, strict=True)) if pairs else None
            )
            summary[label]["scheduledCandidateVsControl"] = compare(
                [row["scheduledP99Us"] for row in batches[study.candidate]],
                [row["scheduledP99Us"] for row in rows],
            )
    return {"target": rate, "summary": summary, "batches": batches}


def clock_probe(guest):
    """Bracket a guest monotonic reading in host time, including control-channel delay."""
    before = time.monotonic_ns()
    guest.stdin.write(b"sync\n")
    guest.stdin.flush()
    if not select.select([guest.stdout], [], [], 20)[0]:
        raise TimeoutError("Guest clock probe timed out")
    at = int(guest.stdout.readline())
    return {"before": before, "guest": at, "after": time.monotonic_ns()}


def host_samples(path):
    """Convert VM CPU, runnable and host timestamps from Mach ticks to nanoseconds."""
    with path.open() as stream:
        numer, denom = map(int, next(stream).split())
        result = []
        for line in stream:
            at, cpu, runnable = (int(x) * numer // denom for x in line.split())
            result.append({"at": at, "cpu": cpu, "runnable": runnable})
        return result


@dataclass(frozen=True)
class Split:
    """Keep PostgreSQL and Kestrel in Linux and select only the load generator location."""

    linux: Linux
    location: str
    host_monitor: Path
    guest_monitor: Path
    rate: int = 0

    def connection(self, *args):
        """Keep PostgreSQL on the existing direct private bridge."""
        return self.linux.connection(*args)

    def application(self, *args):
        """Use the original Linux service launch and lifecycle."""
        return self.linux.application(*args)

    def url(self, label, conn):
        """Use Docker's loopback-only published port for macOS requests."""
        client = HOST if self.location == "mac" else self.linux
        return client.url(label, conn)

    def measure(self, client, config, raw):
        """Sample host and guest independently across warmup and timed requests."""
        if self.rate:
            dump(config, {**read_json(config), "Rate": self.rate})
        name = self.linux.name
        path = self.linux.install(self.guest_monitor, "observer")
        # Match the disk owner rather than assuming every Apple VM is Docker.
        disks = list(
            (Path.home() / "Library/Containers/com.docker.docker/Data/vms").glob(
                "*/data/Docker.raw"
            )
        )
        if not disks:
            raise RuntimeError("Docker Desktop disk unavailable")
        owners = set(capture("lsof", "-t", *disks).splitlines())
        (vm,) = owners.intersection(
            capture(
                "pgrep", "-x", "com.apple.Virtualization.VirtualMachine"
            ).splitlines()
        )
        host_log = raw.parent / "host-scheduler.txt"
        guest_log = raw.parent / "guest-scheduler.json"
        command = [
            "docker",
            "exec",
            "-i",
            name,
            "dotnet",
            f"{path}/Guest.dll",
            "/tmp/clock.json",
        ]
        runner = HOST if self.location == "mac" else self.linux
        with (
            host_log.open("wb") as log,
            subprocess.Popen([self.host_monitor, vm], stdout=log) as observer,
        ):
            try:
                with subprocess.Popen(
                    command, stdin=subprocess.PIPE, stdout=subprocess.PIPE
                ) as guest:
                    try:
                        probes = [clock_probe(guest) for _ in range(8)]
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            pending = pool.submit(runner.measure, client, config, raw)
                            while not pending.done():
                                probes.append(clock_probe(guest))
                                time.sleep(0.1)
                            metadata = pending.result()
                        probes.extend(clock_probe(guest) for _ in range(8))
                    finally:
                        guest.stdin.close()
                        guest.wait(timeout=30)
                if guest.returncode or observer.poll() is not None:
                    raise RuntimeError("Guest or VM monitor exited unexpectedly")
            finally:
                observer.terminate()
        capture("docker", "cp", f"{name}:/tmp/clock.json", guest_log)
        if self.location == "mac":
            metadata["placement"] = self.linux.evidence()
        metadata["scheduler"] = {
            "location": self.location,
            "probes": probes,
            "host": host_samples(host_log),
            "guest": read_json(guest_log),
            "runtime": [
                line.split(" [")[0]
                for line in capture("dotnet", "--list-runtimes").splitlines()
            ]
            if self.location == "mac"
            else metadata["placement"]["runtimes"],
        }
        return metadata


def clock_bounds(trace):
    """Intersect two-way control probes under a constant guest-minus-host offset."""
    probes = trace["probes"]
    if len(probes) < 16 or any(p["before"] > p["after"] for p in probes):
        raise ValueError("Incomplete clock probes")
    low = max(p["guest"] - p["after"] for p in probes)
    high = min(p["guest"] - p["before"] for p in probes)
    if high < low or high - low > 1_000_000:
        raise ValueError("Inconsistent or imprecise host and guest clocks")
    return low, high


def request_bounds(batch):
    """Bound clock offset using nonnegative outbound and return transport times."""
    lower = []
    upper = []
    for t, row in zip(batch["ticks"], batch["stages"], strict=True):
        stage = decode(dispatch.Stage, row)
        upper.append(stage.write_to_pipe)
        lower.append(stage.response_start - stage.start - t)
    return max(lower), min(upper)


def during(samples, stamps, start, end):
    """Bracket a timed interval with independent scheduler samples."""
    left = bisect_right(stamps, start) - 1
    right = bisect_left(stamps, end)
    if left < 0 or right >= len(samples):
        raise ValueError("Missing scheduler coverage")
    return samples[left : right + 1]


def pauses(samples, origin, uncertainty, *, guest):
    """Keep gaps of at least 5 ms after removing clock error and monitor work."""
    for a, b in pairwise(samples):
        if guest and b["pause"] != a["pause"]:
            continue
        start = a["at"] - origin + uncertainty
        end = (b["begin"] if guest else b["at"]) - origin - uncertainty
        if end - start >= GAP:
            yield start, end


def near_p99(points, frequency):
    """Summarize the same HTTP-ranked requests at each stage, excluding extreme bursts."""
    ordered = sorted(points, key=lambda point: point.total)
    start = ceil(0.985 * len(ordered))
    stop = ceil(0.995 * len(ordered))
    return dispatch.describe(ordered[start:stop], frequency)


def stage_differences(observations, study):
    """Compare within-round stage means in the HTTP band, with each round weighted equally."""
    result = {}
    for label in study.labels:
        if label == study.candidate:
            continue
        pairs = []
        for trial in observations.values():
            rows = trial["batches"]
            for new, old in zip(rows[study.candidate], rows[label], strict=True):
                base = old["nearP99"]["meanUs"]
                pairs.append(
                    {
                        key: value - base[key]
                        for key, value in new["nearP99"]["meanUs"].items()
                    }
                )
        result[label] = {key: median(pair[key] for pair in pairs) for key in pairs[0]}
    return result


def observation(batch, host, guest, bounds, location, cutoff, *, frequency=None):
    """Compare long client waits with host and guest scheduler traces from one batch."""
    low, high = bounds
    offset = (low + high) // 2
    error = high - offset
    origin = batch["origin"]
    mac = location == "mac"
    host_start = origin if mac else origin - offset
    guest_start = origin + offset if mac else origin
    elapsed = batch["elapsed"]
    vm = during(*host, host_start, host_start + elapsed)
    linux = during(*guest, guest_start, guest_start + elapsed)
    host_gaps = list(pauses(vm, host_start, 0 if mac else error, guest=False))
    guest_gaps = list(pauses(linux, guest_start, error if mac else 0, guest=True))
    # Only the client-write to server-pipe interval crosses clocks on the
    # inbound side. Delivery is the remaining time on the client clock.
    wire_shift = offset if mac else 0
    points = list(dispatch.samples(batch, clock_offset=wire_shift))
    slow = [p for p in points if p.total > 10_000_000]
    half = elapsed // 2

    def count(windows, offsets=(0,)):
        """Count each slow request once, including the shifted negative control."""
        return sum(tails.matches(p, windows, GAP, offsets) for p in slow)

    # Preserve full host accounting intervals. CPU time is summed across
    # vCPUs and can exceed the elapsed duration of a sampling gap.
    shared = []
    events = []
    for a, b in host_gaps:
        for c, d in guest_gaps:
            start, end = max(a, c), min(b, d)
            if end - start < GAP:
                continue
            shared.append((start, end))
            matches = [p for p in slow if tails.matches(p, [(start, end)], GAP)]
            if not matches:
                continue
            before, after = during(*host, host_start + a, host_start + b)
            measures = during(*guest, guest_start + c, guest_start + d)
            events.append(
                {
                    "startUs": start / 1000,
                    "overlapUs": (end - start) / 1000,
                    "hostIntervalUs": (after["at"] - before["at"]) / 1000,
                    "cpuUs": (after["cpu"] - before["cpu"]) / 1000,
                    "runnableUs": (after["runnable"] - before["runnable"]) / 1000,
                    "guestIntervalUs": (measures[-1]["at"] - measures[0]["at"]) / 1000,
                    "guestPressureUs": measures[-1]["vmUs"] - measures[0]["vmUs"],
                    "groupPressureUs": measures[-1]["groupUs"] - measures[0]["groupUs"],
                    "requests": len(matches),
                    "coverWholeGap": sum(
                        p.stage.start <= start and p.stage.start + p.total >= end
                        for p in matches
                    ),
                    "maxUs": max(p.total for p in matches) / 1000,
                }
            )
    wall = vm[-1]["at"] - vm[0]["at"]
    cpu = vm[-1]["cpu"] - vm[0]["cpu"]
    runnable = vm[-1]["runnable"] - vm[0]["runnable"]
    result = {
        "over10ms": len(slow),
        "sharedOverlap": count(shared),
        "sharedShifted": count(shared, (half, half - elapsed)),
        "events": events,
        "guestOverlap": count(guest_gaps),
        "guestShifted": count(guest_gaps, (half, half - elapsed)),
        "hostOverlap": count(host_gaps),
        "hostShifted": count(host_gaps, (half, half - elapsed)),
        "guestMaxGapUs": max((b - a for a, b in guest_gaps), default=0) / 1000,
        "hostMaxGapUs": max((b - a for a, b in host_gaps), default=0) / 1000,
        "vmCpuCores": cpu / wall,
        "vmRunnableCores": runnable / wall,
        "guestPressureUs": linux[-1]["vmUs"] - linux[0]["vmUs"],
        "groupPressureUs": linux[-1]["groupUs"] - linux[0]["groupUs"],
        "throttleUs": linux[-1]["throttleUs"] - linux[0]["throttleUs"],
        "clientGc1ms": sum(p.stage.client_gc >= 10000 for p in slow),
        "serverGc1ms": sum(p.stage.server_gc >= 10000 for p in slow),
    }
    if frequency:
        result["nearP99"] = near_p99(points, frequency)
    return result, [p for p in points if p.total >= cutoff], slow


def analyze(data, location, cutoffs):
    """Check common clocks and summarize scheduler overlap for each timed host."""
    trace = data["scheduler"]
    if (
        location not in ("mac", "linux")
        or data["frequency"] != 1_000_000_000
        or trace["location"] != location
    ):
        raise ValueError("Unexpected platform or stopwatch frequency")
    low, high = clock_bounds(trace)
    if location == "mac":
        for batch in data["observations"]:
            a, b = request_bounds(batch)
            low, high = max(low, a), min(high, b)
        if low > high:
            raise ValueError("Inconsistent HTTP clocks")
    devices = []
    for key, fields in (
        ("host", ("cpu", "runnable")),
        ("guest", ("pause", "throttleUs")),
    ):
        samples = trace[key]
        if len(samples) < 2 or (
            key == "guest" and any(s["begin"] > s["at"] for s in samples)
        ):
            raise ValueError("Missing or reversed scheduler samples")
        for prev, cur in pairwise(samples):
            if prev["at"] >= cur["at"] or any(prev[k] > cur[k] for k in fields):
                raise ValueError("Reversed scheduler counters")
        devices.append((samples, [row["at"] for row in samples]))
    rows = {label: [] for label in cutoffs}
    tails_by_host = {label: [] for label in cutoffs}
    long_by_host = {label: [] for label in cutoffs}
    for batch in data["observations"]:
        label = batch["label"]
        stats, tail, slow = observation(
            batch,
            *devices,
            (low, high),
            location,
            cutoffs[label] * 1000,
            frequency=data["frequency"] if "rate" in data else None,
        )
        rows[label].append(stats)
        tails_by_host[label].extend(tail)
        long_by_host[label].extend(slow)
    return {
        "offsetWidthUs": (high - low) / 1000,
        "batches": rows,
        "tail": {
            k: dispatch.describe(v, data["frequency"]) for k, v in tails_by_host.items()
        },
        "long": {
            k: dispatch.describe(v, data["frequency"]) for k, v in long_by_host.items()
        },
    }
