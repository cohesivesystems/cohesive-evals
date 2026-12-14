"""Measure the path from HttpClient to Kestrel and test the socket scheduling policy."""

import argparse
import gzip
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import BUILD
from cohesive_evals.order_details.load import (
    POOL,
    Load,
    build,
    bursts,
    concurrent_summary,
    concurrent_trial,
    expected_hosts,
    sensitivity,
)
from cohesive_evals.order_details.placement import check_route, runner
from cohesive_evals.paired import TRIALS
from cohesive_evals.runtime import run

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "dispatch"
CLIENT = HERE / "allocation/Client"
BASE = ("conventional", "leased")
APP = "Fulfillment.Application.dll"


@dataclass(frozen=True)
class Study:
    """Select a single host intervention and whether to trace HTTP stages."""

    name: str
    candidate: str
    traced: bool

    @property
    def labels(self):
        """Keep both default readers in the same balanced schedule."""
        return (*BASE, self.candidate)

    @property
    def load(self):
        """Use unrestricted leases on both SDK hosts."""
        return Load((32,), 8192, 12, self.labels[1:])

    def sources(self):
        """Pin the entry point changes and client inputs for offline verification."""
        files = [SOURCE / "queue.patch", CLIENT / "Program.cs"]
        if self.traced:
            files.extend(
                [
                    SOURCE / "ingress.patch",
                    SOURCE / "Ingress.cs.in",
                    SOURCE / "client.patch",
                ]
            )
        if self.candidate == "nogc":
            files.append(SOURCE / "pause.patch")
        return {str(p.relative_to(HERE)): sha(p) for p in files}


PROFILE = Study("profile", "threadpool", True)
NATIVE = Study("native", "threadpool", False)
PAUSE = Study("pause", "nogc", True)
STUDIES = (PROFILE, NATIVE, PAUSE)


def prepare_pair(root, prepared, study):
    """Rebuild disposable services, leaving the serial controls and their SDK untouched."""
    import prepare

    root.mkdir()
    for script in ("native.mjs", "layout.mjs", "fixture.mjs"):
        shutil.copy2(prepared / script, root)
    hosts = expected_hosts(prepared / "results", "queued")
    for label in BASE:
        service = root / "conditions" / label
        shutil.copytree(
            prepared / "conditions" / label,
            service,
            ignore=shutil.ignore_patterns("bin", "obj"),
        )
        folder = service / prepare.PROJECT.parent
        run("git", "apply", SOURCE / "queue.patch", cwd=folder)
        if study.traced:
            run("git", "apply", SOURCE / "ingress.patch", cwd=folder)
            shutil.copy2(SOURCE / "Ingress.cs.in", folder / "Ingress.cs")
        if study == PAUSE:
            run("git", "apply", SOURCE / "pause.patch", cwd=folder)
        run("dotnet", "build", prepare.PROJECT, *BUILD, cwd=service, timeout=300)
        files = {p.name: sha(p) for p in sorted((service / prepare.BIN).glob("*.dll"))}
        original = hosts[label]["binaries"]
        if files != {**original, APP: files[APP]} or original[APP] == files[APP]:
            raise ValueError("Expected only the service entry point to change")
        hosts[label]["binaries"] = files
    shutil.copytree(root / "conditions/leased", root / "conditions" / study.candidate)
    return {key: hosts[key] for key in BASE} | {study.candidate: hosts["leased"]}


def collect(root, prepared, study):
    """Use new direct Linux fixtures for every trial and the same client across trials."""
    hosts = prepare_pair(root, prepared, study)
    client = build(
        CLIENT, root, patch=SOURCE / "client.patch" if study.traced else None
    )
    target = root / "results"
    target.mkdir()
    dump(target / "inputs.json", manifest(hosts, client, study))
    reference = {}
    for trial in TRIALS:
        print(root.name, trial, flush=True)
        with runner("direct", hosts) as linux:
            concurrent_trial(
                root,
                target,
                trial,
                hosts,
                client,
                study.load,
                reference,
                placement=linux,
            )


def manifest(hosts, client, study):
    """Bind each set of executable hashes to the actual diagnostic sources."""
    return {
        "sources": study.sources(),
        "client": sha(client),
        "services": {k: v["binaries"][APP] for k, v in hosts.items()},
    }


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
        study.candidate: default if study == PAUSE else 0,
    }
    if default <= 0 or values != {trial: expected for trial in TRIALS}:
        raise ValueError("Unexpected Kestrel I/O queue counts")


def samples(batch):
    """Reconstruct each non-overlapping worker timeline, including response delivery."""
    clients = batch["concurrency"]
    last = [0] * clients
    for i, (total, row) in enumerate(zip(batch["ticks"], batch["stages"], strict=True)):
        (
            start,
            client,
            transport,
            probe,
            dispatch,
            service,
            age,
            pending,
            server_gc,
            client_gc,
            write,
        ) = row
        end = start + total
        delivery = total - sum(row[1:6])
        if (
            min(row[:-1]) < 0
            or write < -1
            or start < last[i % clients]
            or end > batch["elapsed"]
            or delivery < 0
            or write > total - client
        ):
            raise ValueError("Invalid HTTP dispatch timeline")
        last[i % clients] = end
        # The receiver can run before the sending thread returns. Never add
        # the entire client write duration to the cross-process interval.
        yield (
            total,
            client,
            transport,
            probe,
            dispatch,
            service,
            delivery,
            age,
            pending,
            server_gc,
            client_gc,
            write,
        )


def describe(rows, frequency):
    """Report additive stage means, keeping kernel age and write completion separate."""
    if not rows:
        return {"count": 0}
    fields = (
        "http",
        "client",
        "writeToPipe",
        "tcpInfo",
        "dispatch",
        "service",
        "delivery",
    )
    complete = [r for r in rows if 0 <= r[11] <= r[2]]
    return {
        "count": len(rows),
        "meanUs": {
            name: mean(r[i] for r in rows) * 1e6 / frequency
            for i, name in enumerate(fields)
        },
        "asyncWrites": sum(r[11] < 0 for r in rows),
        "overlappingWrites": sum(r[11] > r[2] for r in rows),
        "afterWriteUs": mean(r[2] - r[11] for r in complete) * 1e6 / frequency
        if complete
        else None,
        "meanKernelAgeMs": mean(r[7] for r in rows),
        "kernelAgeAtLeast2ms": sum(r[7] >= 2 for r in rows),
        "pendingWork": sum(r[8] > 0 for r in rows),
        "serverPauseAtLeast1ms": sum(r[9] >= 10000 for r in rows),
        "clientPauseAtLeast1ms": sum(r[10] >= 10000 for r in rows),
    }


def coincident(batch, points, frequency):
    """Test slow entries against GC-bearing intervals on other requests and a shifted control."""
    witnesses = []
    for i, (row, point) in enumerate(zip(batch["stages"], points, strict=True)):
        if point[9] >= 10_000:
            start = row[0] + sum(point[1:4])
            witnesses.append((i, start, start + point[4] + point[5]))
    elapsed = batch["elapsed"]
    shift = elapsed // 2
    for i, (row, point) in enumerate(zip(batch["stages"], points, strict=True)):
        start = row[0]
        entry = start + sum(point[1:5])
        if (entry - start) * 500 < frequency:
            continue

        def match(offsets, start=start, entry=entry, index=i):
            """Require at least one millisecond in common, excluding the request itself."""
            return any(
                (min(entry, b + offset) - max(start, a + offset)) * 1000 >= frequency
                for j, a, b in witnesses
                if index != j
                for offset in offsets
            )

        yield point, match((0,)), match((shift, shift - elapsed))


def stages(folder, cutoffs):
    """Compare combined tails, fixed long waits and entry delays across fresh trials."""
    groups = {k: {"tail": [], "over10ms": [], "entry2ms": []} for k in cutoffs}
    counts = {}
    frequency = None
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        if frequency is not None and frequency != data["frequency"]:
            raise ValueError("Changed monotonic clock")
        frequency = data["frequency"]
        counts[trial] = {k: [] for k in cutoffs}
        for batch in data["observations"]:
            label = batch["label"]
            group = groups[label]
            points = list(samples(batch))
            for point in points:
                if point[0] * 1e6 / frequency >= cutoffs[label]:
                    group["tail"].append(point)
                if point[0] * 100 > frequency:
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


def check_batch(batch, study):
    """Keep the clean comparison free of timestamps and enforce the GC intervention."""
    if ("stages" in batch) != study.traced:
        raise ValueError("Unexpected HTTP instrumentation")
    if batch["label"] == "nogc" and (
        batch["start"]["collections"] != batch["end"]["collections"]
        or any(row[8] for row in batch["stages"])
    ):
        raise ValueError("Server collected during a no-GC batch")


def reports(folder, serial, study):
    """Replay raw HTTP times, provenance, per-backend plan deltas and scheduling controls."""
    baseline = expected_hosts(serial, "queued")
    inputs = read_json(folder / "inputs.json")
    files = inputs["services"]
    if (
        inputs["sources"] != study.sources()
        or tuple(files) != study.labels
        or files["leased"] != files[study.candidate]
        or any(files[k] == baseline[k]["binaries"][APP] for k in BASE)
    ):
        raise ValueError("Changed dispatch inputs")
    hosts = {}
    for name in study.labels:
        base = baseline["leased" if name == study.candidate else name]
        hosts[name] = {**base, "binaries": {**base["binaries"], APP: files[name]}}
    check_queues(read_json(folder / "queues.json"), study)
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        check_route("direct", data["placement"], hosts, POOL)
        if data["clientSha256"] != inputs["client"]:
            raise ValueError("Changed dispatch client")
        for batch in data["observations"]:
            check_batch(batch, study)
    result = {
        "summary": concurrent_summary(folder, hosts, study.load),
        "sensitivity": sensitivity(folder, study.labels),
        "bursts": bursts(folder, study.labels),
    }
    if study == NATIVE:
        reference = concurrent_summary(folder, hosts, study.load, candidate="leased")
        result["summary"]["32"]["leasedVsConventional"] = reference["32"][
            "leasedVsConventional"
        ]
    if study.traced:
        result["stages"] = stages(folder, result["sensitivity"]["allP99Us"])
    return result


def finish(folder, serial, study):
    """Archive the observed transport settings and compute validated reports."""
    dump(folder / "queues.json", queues(folder, study))
    for key, value in reports(folder, serial, study).items():
        dump(folder / f"{key}.json", value)


def main():
    """Collect from a verified --queued workspace or replay the published archive."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--prepared", type=Path, help="Completed --queued workspace")
    args = parser.parse_args()
    root = args.folder.resolve()
    if args.prepared:
        if root.is_relative_to(HERE.parents[3]):
            parser.error("Choose a fresh external workspace")
        root.mkdir()
        prepared = args.prepared.resolve()
        for study in STUDIES:
            collect(root / study.name, prepared, study)
            finish(root / study.name / "results", prepared / "results", study)
    else:
        for study in STUDIES:
            folder = root / study.name
            for key, value in reports(folder, HERE / "burst/serial", study).items():
                if read_json(folder / f"{key}.json") != value:
                    raise ValueError(f"Stale {study.name} {key}")
        print(
            "Verified dispatch intervals, queue counts, GC control and native comparisons"
        )


if __name__ == "__main__":
    main()
