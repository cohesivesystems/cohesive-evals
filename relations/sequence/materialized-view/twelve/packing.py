"""Separate PostgreSQL dependency packing and GIN costs on a verified 50-root fixture."""
import argparse
from itertools import permutations
import json
from pathlib import Path
import subprocess

from child_latency import CYCLES, response, worker
from compare import BASE, HERE, pilot, storage_counts
from persistence import prepare
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def replay(session, database):
    """Run all four arms in every order and reject incomplete or reordered SQL output."""
    orders = list(permutations(("sdk_gin", "sdk_plain", "ready_gin", "ready_plain")))
    # Space neighboring orders apart so the first position rotates on every round.
    orders = [orders[i + offset] for i in range(6) for offset in (0, 6, 12, 18)]
    arms = [(arm, retired) for i, order in enumerate(orders)
            for retired in ((0, 5) if i % 2 == 0 else (5, 0)) for arm in order]
    commands = "\n".join(f"call pg_temp.replay('{arm}', {retired});" for arm, retired in arms)
    sql = (HERE / "packing.sql").read_text().replace("-- RUNS", commands)
    result = run("docker", "exec", "-i", session.container, "psql", "-XqAt", "-U", "postgres",
                 "-d", database, "-v", "ON_ERROR_STOP=1", text=True, stdout=subprocess.PIPE, input=sql)
    rows = json.loads(result.stdout)
    if [(row["arm"], row["retired"]) for row in rows] != arms:
        raise ValueError("Incomplete replay schedule")
    return rows


def measure(output, sdk):
    """Verify the pinned SDK workload before replaying its actual stored memberships."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    revision = baseline["revisions"]["candidate"]
    for path, digest in read_json(HERE / "qualified.json")["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "packing", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, revision, baseline["groupedSource"])
        database = "packing_50"
        session.condition = database
        with worker(session, port, output / "candidate", database, True) as process:
            for cycle in range(CYCLES + 1):
                print("run", file=process.stdin, flush=True)
                line = response(process, database)
                if cycle < CYCLES and line != "ready":
                    raise ValueError("Lost cycle barrier")
            samples = json.loads(line)
            if process.wait(timeout=30) or len(samples) != CYCLES * 3:
                raise ValueError("Incomplete verified workload")
        storage = storage_counts(session, database, grouped=True)
        session.condition = "replay"
        rows = replay(session, database)
        paths = ("packing.py", "packing.sql", "persistence.py", "child_latency.py", "benchmark/Program.cs",
                 "benchmark/Sustained.cs", "compare.py", "typescript_compare.py", "children-comparison.json", "qualified.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, storage=storage, samples=samples, rows=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
