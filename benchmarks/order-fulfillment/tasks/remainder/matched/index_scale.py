"""Measure optional secondary indexes on fixed HTTP keys as unrelated data grows."""
import argparse
import json
from pathlib import Path

from client import SIZE
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.harness.sandbox import files
from cohesive_evals.runtimes import Runtime
from diagnose import get, logs, summarize
from fixture import setup
from measure import (CLIENT, ENV, HERE, IMAGE, RUST, SDK, TASK, carried_database, command,
                     compiled_host, inputs, requests, serve, sql)

SIZES = (2 * SIZE, 10 * SIZE, 40 * SIZE)
MODES = ("scan", "indexed")
REPEATS = 3
INDEXED = Runtime(RUST.build, ("./runtime", "serve", "Indexed.cohesive"))


def verify_pair(work):
    """Reject any deployment change beyond the single typed reservation lookup."""
    baseline = read_json(work / "Candidate.cohesive")["model"]
    candidate = read_json(work / "Indexed.cohesive")["model"]
    placement = dict(subject=dict(id="example/reservation", revision=4), resource="primary",
                     components=["scope"], independent=[], indexes=["orderId"])
    if baseline["infrastructure"]["placements"]:
        raise ValueError("Expected the unindexed control")
    baseline["infrastructure"]["placements"] = [placement]
    if baseline != candidate:
        raise ValueError("Unexpected indexed deployment")


def plan(host, db, runtime):
    """After timing, restart with auto_explain and force a generic plan for one balance."""
    sql(db, """
        ALTER DATABASE orders SET session_preload_libraries='auto_explain';
        ALTER DATABASE orders SET auto_explain.log_format='json';
        ALTER DATABASE orders SET auto_explain.log_analyze=on;
        ALTER DATABASE orders SET auto_explain.log_timing=off;
        ALTER DATABASE orders SET auto_explain.log_min_duration=0;
        ALTER DATABASE orders SET log_statement='all';
        ALTER DATABASE orders SET plan_cache_mode='force_generic_plan';
    """)
    with serve(host, runtime=runtime):
        offset = len(logs(db))
        result = get(host, "/orders/item1/reservation-balance")
        if result != (200, dict(id="item1", status="Cancelled", shipped=1, cancelled=2, outstanding=0)):
            raise ValueError("Incorrect diagnostic balance")
        trace = summarize(logs(db)[offset:])
        [lookup] = [p for p in trace["plans"] if p["root"] == "Limit"]
        return lookup["scans"]


def trial(host, db, copies, mode):
    """Load a clean store, time a bulk write, verify ledgers and inspect the live plan."""
    runtime = INDEXED if mode == "indexed" else RUST
    deployment = runtime.program[-1]
    sql(db, (TASK / "lean-rust/upgrade.sql").read_text())
    if mode == "indexed":
        command(host, "env", "COHESIVE_SETUP=1", "./runtime", "prepare-indexes", deployment)
    report = json.loads(command(host, "./runtime", "inspect-infra", deployment).stdout)
    indexes = report.get("indexes", [])
    if len(indexes) != int(mode == "indexed") or any(not i["valid"] for i in indexes):
        raise ValueError("Index did not qualify")
    [write] = json.loads(sql(db, setup("lean-rust", copies, explain=True)))
    size = int(sql(db, """SELECT coalesce(sum(pg_relation_size(i.indexrelid)),0)
        FROM pg_index i WHERE i.indrelid='cohesive.entities'::regclass AND NOT i.indisprimary"""))
    cells = requests(host, db, "lean-rust", runtime, copies)
    return dict(copies=copies, mode=mode, indexBytes=size, indexes=indexes, cells=cells,
                writeMs=write["Execution Time"], walBytes=write["Plan"]["WAL Bytes"],
                scans=plan(host, db, runtime))


def schedule(reverse=False):
    """Rotate dataset order and alternate which member of a pair runs first."""
    for repeat in range(REPEATS):
        for pos, copies in enumerate(SIZES[repeat:] + SIZES[:repeat]):
            for mode in MODES if (repeat + pos) % 2 == int(reverse) else reversed(MODES):
                yield repeat, copies, mode


def measure(root, output, reverse):
    """Use one release binary in a disconnected host and a separate restore for every run."""
    _, work, archive, digest = inputs(root, "lean-rust")
    verify_pair(work)
    output.mkdir(parents=True)
    dump(output / "manifest.json", dict(archive=digest, sources=files(work), postgres=IMAGE,
         host=SDK, client=CLIENT, clientSha=sha(HERE / "client.py"), builder=sha(HERE / "build-index.sh")))
    with compiled_host(work, environment=ENV, runtime=RUST) as (host, build):
        build.check_returncode()
        for repeat, copies, mode in schedule(reverse):
            print(repeat, copies, mode, flush=True)
            with carried_database(host, archive, digest) as db:
                row = trial(host, db, copies, mode)
            dump(output / f"{repeat}-{copies}-{mode}.json", row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reverse", action="store_true", help="Swap the two deployments in every pair")
    args = parser.parse_args()
    measure(args.inputs.resolve(), args.output.resolve(), args.reverse)
