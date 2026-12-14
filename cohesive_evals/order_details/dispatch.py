"""Decode HTTP dispatch samples and attribute waits to measured intervals."""

from statistics import mean
from typing import NamedTuple

from cohesive_evals.paired import TRIALS


class Stage(NamedTuple):
    """Named wire fields, ordered once for the original compact archive."""

    start: int
    client: int
    writeToPipe: int
    tcpInfo: int
    dispatch: int
    service: int
    age: int
    pending: int
    serverGc: int
    clientGc: int
    write: int

    @property
    def sampled(self):
        """Return the end of socket sampling relative to batch start."""
        return self.start + self.client + self.writeToPipe + self.tcpInfo

    @property
    def entry(self):
        """Return the instant of middleware entry relative to batch start."""
        return self.sampled + self.dispatch


class Sample(NamedTuple):
    """Attach the HTTP duration without rearranging any wire fields."""

    http: int
    stage: Stage

    @property
    def delivery(self):
        """Return the remaining duration after response start."""
        return self.stage.start + self.http - self.stage.entry - self.stage.service


def decode(row):
    """Accept named JSON and the frozen v1 array, rejecting missing or extra fields."""
    try:
        return Stage(**row) if isinstance(row, dict) else Stage(*row)
    except TypeError as error:
        raise ValueError("Invalid dispatch fields") from error


def queues(folder, study):
    """Extract only the effective Kestrel option from each Linux service startup log."""
    result = {}
    for trial in TRIALS:
        result[trial] = {}
        for label in study.labels:
            lines = (folder / trial / label / "host.log").read_text().splitlines()
            (value,) = [
                line.removeprefix("IOQueueCount=")
                for line in lines
                if line.startswith("IOQueueCount=")
            ]
            result[trial][label] = int(value)
    return result


def check_queues(values, study):
    """Check the default hosts and the selected intervention on every trial."""
    default = values[TRIALS[0]]["leased"]
    expected = {
        "conventional": default,
        "leased": default,
        study.candidate: default if study.no_gc else 0,
    }
    if default <= 0 or values != {trial: expected for trial in TRIALS}:
        raise ValueError("Unexpected Kestrel I/O queue counts")


def samples(batch):
    """Validate non-overlapping worker timelines and derive response delivery."""
    clients = batch["concurrency"]
    last = [0] * clients
    for i, (total, row) in enumerate(zip(batch["ticks"], batch["stages"], strict=True)):
        stage = decode(row)
        sample = Sample(total, stage)
        end = stage.start + total
        if (
            min(stage._replace(write=0)) < 0
            or stage.write < -1
            or stage.start < last[i % clients]
            or end > batch["elapsed"]
            or sample.delivery < 0
            or stage.write > total - stage.client
        ):
            raise ValueError("Invalid HTTP dispatch timeline")
        last[i % clients] = end
        yield sample


def describe(rows, frequency):
    """Report additive stage means, keeping kernel age and write completion separate."""
    if not rows:
        return {"count": 0}
    stages = [row.stage for row in rows]
    # A receiver may run before the sending thread returns. Keep the write
    # duration separate from the cross-process interval to avoid double counting.
    complete = [s for s in stages if 0 <= s.write <= s.writeToPipe]

    def micros(values):
        """Convert the mean of monotonic clock ticks to microseconds."""
        return mean(values) * 1e6 / frequency

    return {
        "count": len(rows),
        "meanUs": {
            "http": micros(r.http for r in rows),
            "client": micros(s.client for s in stages),
            "writeToPipe": micros(s.writeToPipe for s in stages),
            "tcpInfo": micros(s.tcpInfo for s in stages),
            "dispatch": micros(s.dispatch for s in stages),
            "service": micros(s.service for s in stages),
            "delivery": micros(r.delivery for r in rows),
        },
        "asyncWrites": sum(s.write < 0 for s in stages),
        "overlappingWrites": sum(s.write > s.writeToPipe for s in stages),
        "afterWriteUs": micros(s.writeToPipe - s.write for s in complete)
        if complete
        else None,
        "meanKernelAgeMs": mean(s.age for s in stages),
        "kernelAgeAtLeast2ms": sum(s.age >= 2 for s in stages),
        "pendingWork": sum(s.pending > 0 for s in stages),
        "serverPauseAtLeast1ms": sum(s.serverGc >= 10000 for s in stages),
        "clientPauseAtLeast1ms": sum(s.clientGc >= 10000 for s in stages),
    }


def coincident(batch, points, frequency):
    """Match slow entries to other requests reporting a GC pause and a shifted control."""
    witnesses = [
        (i, s.sampled, s.entry + s.service)
        for i, (_, s) in enumerate(points)
        if s.serverGc >= 10_000
    ]
    elapsed = batch["elapsed"]
    shift = elapsed // 2

    def match(index, s, offsets):
        """Require at least one millisecond of overlap, excluding the same request."""
        return any(
            (min(s.entry, b + offset) - max(s.start, a + offset)) * 1000 >= frequency
            for j, a, b in witnesses
            if index != j
            for offset in offsets
        )

    for i, point in enumerate(points):
        s = point.stage
        if (s.entry - s.start) * 500 >= frequency:
            yield point, match(i, s, (0,)), match(i, s, (shift, shift - elapsed))


def stages(trials, cutoffs):
    """Compare combined tails, fixed long waits and entry delays across fresh trials."""
    groups = {k: {"tail": [], "over10ms": [], "entry2ms": []} for k in cutoffs}
    counts = {}
    frequency = None
    for trial, data in trials.items():
        if frequency is not None and frequency != data["frequency"]:
            raise ValueError("Changed monotonic clock")
        frequency = data["frequency"]
        counts[trial] = {k: [] for k in cutoffs}
        for batch in data["observations"]:
            label = batch["label"]
            group = groups[label]
            points = list(samples(batch))
            for point in points:
                if point.http * 1e6 / frequency >= cutoffs[label]:
                    group["tail"].append(point)
                if point.http * 100 > frequency:
                    group["over10ms"].append(point)
            slow = list(coincident(batch, points, frequency))
            group["entry2ms"].extend(s[0] for s in slow)
            counts[trial][label].append(
                {
                    "gen2": batch["end"]["collections"][2]
                    - batch["start"]["collections"][2],
                    "slow": len(slow),
                    "otherPause": sum(s[1] for s in slow),
                    "shifted": sum(s[2] for s in slow),
                }
            )
    return {
        "readers": {
            label: {k: describe(v, frequency) for k, v in group.items()}
            for label, group in groups.items()
        },
        "batches": counts,
    }


def check_batch(batch, study, version=1):
    """Keep the clean comparison free of timestamps and enforce the GC intervention."""
    if ("stages" in batch) != study.traced:
        raise ValueError("Unexpected HTTP instrumentation")
    if study.traced:
        row_type = dict if version == 2 else list
        if any(not isinstance(row, row_type) for row in batch["stages"]):
            raise ValueError("Dispatch rows disagree with the manifest version")
    if (
        study.no_gc
        and batch["label"] == study.candidate
        and (
            batch["start"]["collections"] != batch["end"]["collections"]
            or any(decode(row).serverGc for row in batch["stages"])
        )
    ):
        raise ValueError("Server collected during a no-GC batch")
