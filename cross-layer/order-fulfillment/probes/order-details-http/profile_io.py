"""Separate server durations, socket delivery and reader resumption at 32 clients."""

import argparse
import csv
import gzip
import json
import shutil
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from statistics import mean

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import ADAPTER, REGISTRY
from cohesive_evals.order_details.load import (
    Load,
    build_profile,
    concurrent,
    concurrent_summary,
    expected_hosts,
    percentile,
    sensitivity,
)
from cohesive_evals.paired import TRIALS
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

TAIL = Path(__file__).resolve().parent / "tail"
CLIENT = TAIL.parent / "allocation/Client"
HERE = Path(__file__).resolve().parent
SOURCE = HERE / "io"
LOG = (
    "-c",
    "logging_collector=on",
    "-c",
    "log_destination=csvlog",
    "-c",
    "log_directory=/tmp",
    "-c",
    "log_filename=timings.log",
    "-c",
    "log_rotation_size=0",
    "-c",
    "log_parameter_max_length=0",
    "-c",
    "log_min_duration_statement=0",
)


@contextmanager
def logged(output, prefix, failure):
    """Capture PostgreSQL durations in a private workspace before fixture teardown."""
    with verification_run(output, prefix, failure, server_args=LOG) as db:
        yield db
        csv = capture("docker", "exec", db.container, "cat", "/tmp/timings.csv")
        (output / "server.csv").write_text(csv)


LABELS = ("conventional", "recycled", "split", "noreset")
PROFILE = Load((32,), 4096, 8)


def probes():
    """Pin only the files applied to diagnostic services and clients."""
    return {
        str(path.relative_to(HERE)): sha(path)
        for path in (
            SOURCE / "TailTiming.cs.in",
            SOURCE / "program.patch",
            SOURCE / "pool.patch",
            TAIL / "client.patch",
            TAIL / "control.patch",
            TAIL / "sdk.patch",
        )
    }


def prepare_hosts(work, sdk):
    """Use identical DLLs for the SDK and both socket controls."""
    work.mkdir()
    hosts = build_profile(
        work,
        sdk,
        source_dir=SOURCE,
        study="async-state",
        baseline=TAIL / "serial",
        labels=LABELS[:3],
        pool_patch=SOURCE / "pool.patch",
    )
    shutil.copytree(work / "conditions/recycled", work / "conditions/noreset")
    hosts["noreset"] = hosts["recycled"]
    dump(work / "hosts.json", hosts)
    dump(
        work / "inputs.json",
        {
            "sdk": read_json(work / "sdk.json"),
            "probes": probes(),
            "binaries": {label: h["binaries"] for label, h in hosts.items()},
        },
    )


def collect(work, destination, log):
    """Repeat the socket experiment with or without detailed PostgreSQL timing."""
    destination.mkdir()
    hosts = read_json(work / "hosts.json")
    concurrent(
        work,
        destination,
        hosts,
        CLIENT,
        PROFILE,
        patch=TAIL / "client.patch",
        native=logged if log else None,
    )
    folder = destination / "concurrent"
    dump(folder / "summary.json", concurrent_summary(folder, hosts, PROFILE))
    if log:
        for trial in TRIALS:
            collect_server(folder, hosts, trial)
    dump(folder / "stages.json", stages(folder, log))


def backend_rows(path, sql, reset):
    """Keep only prepared durations between the last two full-pool snapshots, by PID."""
    records = defaultdict(list)
    windows = defaultdict(list)
    with path.open(newline="") as stream:
        for row in csv.reader(stream):
            if len(row) < 14:
                continue
            message = row[13]
            if not message.startswith("duration: "):
                continue
            pid = int(row[3])
            if (
                "execute " in message
                and ": SELECT statement, generic_plans, custom_plans FROM pg_prepared_statements"
                in message
            ):
                windows[pid].append(records.pop(pid, []))
                continue
            duration = round(float(message.split()[1]) * 1000)
            if "statement: SET SESSION AUTHORIZATION DEFAULT;" in message:
                records[pid].append(("reset", duration))
            elif message.endswith(": " + sql):
                operation = message.split()[3]
                if operation in ("bind", "execute"):
                    records[pid].append((operation, duration))
    result = {}
    for pid, snapshots in windows.items():
        if len(snapshots) < 2:
            continue
        events = snapshots[-1]
        # The final counter snapshot also rents a connection and resets it.
        if reset and (not events or events.pop()[0] != "reset"):
            raise ValueError("Missing reset before pool inspection")
        fields = ("reset", "bind", "execute") if reset else ("bind", "execute")
        rows = []
        for i in range(0, len(events), len(fields)):
            group = events[i : i + len(fields)]
            if tuple(item[0] for item in group) != fields:
                raise ValueError(f"Unexpected backend sequence {pid}")
            rows.append([v for _, v in group])
        result[str(pid)] = rows
    return result


def collect_server(folder, hosts, trial):
    """Extract per-session durations, keeping all SQL and raw logs outside the archive."""
    values = {
        name: backend_rows(
            folder / trial / name / "postgres/server.csv",
            host["before"]["sql"],
            name != "noreset",
        )
        for name, host in hosts.items()
    }
    body = json.dumps(values, separators=(",", ":")).encode()
    (folder / f"{trial}.server.json.gz").write_bytes(gzip.compress(body, mtime=0))


def server_rows(data, label, server, digest):
    """Match prepared deltas by backend and per-session ordinal, rejecting lost samples."""

    def counts(phase):
        """Use only the lookup statement, independent of other prepared commands."""
        return {b["pid"]: sum(b["plans"][digest]) for b in data[phase][label]}

    before, after = counts("before"), counts("after")
    result = {}
    if server is not None and set(server) != set(map(str, before)):
        raise ValueError("Unexpected backend identities")
    for pid in before:
        n = after[pid] - before[pid]
        samples = server[str(pid)] if server is not None else [None] * n
        if len(samples) != n:
            raise ValueError(f"Wrong execution count {label} {pid} {n} {len(samples)}")
        for index, durations in enumerate(samples, 1):
            result[pid, index] = durations
    return result


def event(label, ticks, row, frequency, remaining):
    """Account for all socket reads before ExecuteReaderAsync returned on one request."""
    if len(row) != 14 or min(row) < 0 or sum(row[:6]) > ticks:
        raise ValueError("Invalid stage boundary")
    pid, index, first, size, reads, sync, worker, _ = row[6:]
    if not 0 < first <= size or reads < 1 or sync + worker > reads:
        raise ValueError("Invalid network receive")
    if (pid, index) not in remaining:
        raise ValueError("Missing or duplicated backend ordinal")
    server = remaining.pop((pid, index))
    names = ("entry", "setup", "dispatch", "socket", "handoff", "provider", "finish")
    us = dict(
        zip(
            names,
            (v * 1e6 / frequency for v in [*row[:6], ticks - sum(row[:6])]),
            strict=True,
        )
    )
    us["total"] = ticks * 1e6 / frequency
    if server is not None:
        reset = label != "noreset"
        if len(server) != 2 + int(reset) or min(server) < 0:
            raise ValueError("Invalid PostgreSQL durations")
        us.update(reset=server[0] if reset else 0, bind=server[-2], execute=server[-1])
        # Server work overlaps dispatch and delivery. Never charge the residual
        # to the network alone or truncate negative observations.
        us["residual"] = us["dispatch"] + us["socket"] - sum(server)
    return dict(
        us,
        reads=reads,
        multiple=int(reads > 1),
        immediate=sync,
        workerCompletions=worker,
        bytes=size,
        firstBytes=first,
    )


def describe(rows):
    """Use common populations for all components, including queue and server times."""
    return {
        "count": len(rows),
        "mean": {k: mean(r[k] for r in rows) for k in rows[0]},
        "p99": {
            k: percentile([r[k] for r in rows])
            for k in rows[0]
            if k not in ("multiple", "immediate", "workerCompletions")
        },
    }


def stages(folder, logged_run, trials=TRIALS):
    """Join each independent server stream by backend ordinal and select each batch's HTTP tail."""
    original = expected_hosts(TAIL / "serial", "async-state")
    all_rows = {label: [] for label in LABELS}
    slow = {label: [] for label in LABELS}
    by_trial = {}
    for trial in trials:
        data = json.loads(gzip.decompress((folder / f"{trial}.json.gz").read_bytes()))
        server = (
            json.loads(
                gzip.decompress((folder / f"{trial}.server.json.gz").read_bytes())
            )
            if logged_run
            else {}
        )
        by_trial[trial] = {}
        for label in LABELS:
            baseline = original[
                "conventional" if label == "conventional" else "recycled"
            ]
            pending = server_rows(
                data,
                label,
                server[label] if logged_run else None,
                baseline["before"]["statementSha256"],
            )
            tail = []
            for batch in data["observations"]:
                if batch["label"] != label:
                    continue
                cutoff = percentile(batch["ticks"])
                for ticks, row in zip(batch["ticks"], batch["stages"], strict=True):
                    sample = event(label, ticks, row, data["frequency"], pending)
                    all_rows[label].append(sample)
                    if ticks >= cutoff:
                        tail.append(sample)
            if pending:
                raise ValueError("Unmatched prepared executions")
            slow[label].extend(tail)
            by_trial[trial][label] = describe(tail)
    return {
        "all": {k: describe(v) for k, v in all_rows.items()},
        "tail": {k: describe(v) for k, v in slow.items()},
        "trialTails": by_trial,
    }


def diagnostic_hosts(inputs):
    """Reject changed SDK, instrumentation or provider identities before replay."""
    original = expected_hosts(TAIL / "serial", "async-state")
    bins = inputs["binaries"]
    if (
        inputs["sdk"] != read_json(TAIL / "serial/sdk.json")
        or inputs["probes"] != probes()
        or tuple(bins) != LABELS
        or not bins["split"] == bins["noreset"] == bins["recycled"]
        or bins["split"][ADAPTER] == original["recycled"]["binaries"][ADAPTER]
    ):
        raise ValueError("Invalid IO inputs")
    hosts = {}
    for name, dlls in bins.items():
        base = original["conventional" if name == "conventional" else "recycled"]
        if dlls["Npgsql.dll"] != base["binaries"]["Npgsql.dll"]:
            raise ValueError("Changed driver")
        hosts[name] = {**base, "binaries": dlls}
    return hosts


SESSIONS = REGISTRY["parallel"].study.sessions
COMPARISONS = {
    "long": Load((32,), 8192, 12, sessions=SESSIONS),
    "mixed": Load(sessions=SESSIONS),
}


def bursts(folder, labels):
    """Count waits over 10 ms per 32-client batch without discarding any requests."""
    result = {}
    for trial in TRIALS:
        with gzip.open(folder / f"{trial}.json.gz", "rt") as stream:
            data = json.load(stream)
        result[trial] = {
            label: [
                sum(ticks * 100 > data["frequency"] for ticks in batch["ticks"])
                for batch in data["observations"]
                if batch["label"] == label and batch["concurrency"] == 32
            ]
            for label in labels
        }
    return result


def compare_sessions(prepared, destination, load):
    """Time ordinary and leased reads with unchanged sockets and no server logging."""
    hosts = expected_hosts(prepared / "results", "parallel")
    destination.mkdir()
    concurrent(prepared, destination, hosts, CLIENT, load)
    folder = destination / "concurrent"
    dump(folder / "summary.json", concurrent_summary(folder, hosts, load))
    dump(folder / "sensitivity.json", sensitivity(folder, tuple(hosts)))
    dump(folder / "bursts.json", bursts(folder, hosts))


def verify(root):
    """Reconcile logged and unlogged observations, including every per-backend duration."""
    hosts = diagnostic_hosts(read_json(root / "inputs.json"))
    for name in ("logged", "plain"):
        folder = root / name
        if concurrent_summary(folder, hosts, PROFILE) != read_json(
            folder / "summary.json"
        ):
            raise ValueError("Stale IO comparison")
        if stages(folder, name == "logged") != read_json(folder / "stages.json"):
            raise ValueError("Stale socket timing summary")

    current = expected_hosts(root / "serial", "parallel")
    for name, load in COMPARISONS.items():
        if concurrent_summary(root / name, current, load) != read_json(
            root / name / "summary.json"
        ):
            raise ValueError("Stale session comparison")
        if sensitivity(root / name, tuple(current)) != read_json(
            root / name / "sensitivity.json"
        ):
            raise ValueError("Stale combined p99")
        if bursts(root / name, current) != read_json(root / name / "bursts.json"):
            raise ValueError("Stale long wait counts")


def main():
    """Replay an evidence directory, or build and collect fresh trials outside the checkout."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument(
        "--sdk", type=Path, help="Published SDK checkout for fresh diagnostic builds"
    )
    parser.add_argument(
        "--prepared",
        type=Path,
        help="Completed --parallel workspace for both session schedules",
    )
    args = parser.parse_args()
    work = args.work.resolve()
    if args.sdk and args.prepared:
        parser.error("Choose a diagnostic or uninstrumented run")
    if not args.sdk and not args.prepared:
        verify(work)
        print("Verified all socket timings and backend durations")
        return
    if work.is_relative_to(HERE.parents[3]):
        parser.error("Choose an external work directory")
    work.mkdir()
    if args.prepared:
        for name, load in COMPARISONS.items():
            compare_sessions(args.prepared.resolve(), work / name, load)
        return
    prepare_hosts(work / "diag", args.sdk.resolve())
    for name in ("logged", "plain"):
        collect(work / "diag", work / name, name == "logged")


if __name__ == "__main__":
    main()
