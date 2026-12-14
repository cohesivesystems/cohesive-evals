"""Match prepared PostgreSQL durations to the measured interval on each backend."""

import csv
from collections import defaultdict
from contextlib import contextmanager

from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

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


def backend_rows(path, sql, reset, *, backend=None):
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
            if backend is not None and pid != backend:
                continue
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
