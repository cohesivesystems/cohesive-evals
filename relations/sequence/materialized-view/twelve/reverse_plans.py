"""Replay verified #764 reverse lookups on both stores and check a single-key SQL alternative."""
import argparse
import json
from pathlib import Path
import subprocess

from compare import HERE, pilot, storage_counts
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def summarize(record):
    """Validate every ordered page against the fixture and retain representative execution plans."""
    key = record["key"]
    expected = {"single": range(1, 2), "group": range(1, 65), "other": range(2, 2049)}[key]
    ids = [f"{i:04d}" for i in expected]
    batches = [ids[i:i + 20] for i in range(0, len(ids), 20)] + [[]]
    pages = record.pop("pages")
    if [p["roots"] for p in pages] != batches:
        raise pilot.VerdictError("ordered reverse pages", f"{record['variant']} {key}")
    plans = [p["plan"] for p in pages]
    if any(p["Plan"]["Actual Rows"] != len(batch) for p, batch in zip(plans, batches, strict=True)):
        raise pilot.VerdictError("explained row counts", key)
    keep = sorted({0, len(pages) // 2, len(pages) - 2, len(pages) - 1})
    return dict(**record, roots=len(ids), calls=len(pages),
                hits=sum(p["Plan"]["Shared Hit Blocks"] for p in plans),
                reads=sum(p["Plan"]["Shared Read Blocks"] for p in plans),
                executionMs=sum(p["Execution Time"] for p in plans),
                planningMs=sum(p["Planning Time"] for p in plans),
                examples=[pages[i] for i in keep])


def measure(output, build):
    """Reuse trusted comparison binaries after checking their recorded fixture and SDK provenance."""
    baseline = read_json(HERE / "layout-diagnostics.json")["conditions"]
    report = read_json(build / "report.json")
    if not report["passed"] or not report["conditions"]["diagnostics"]:
        raise ValueError("Supply a successful grouped scale diagnostic build")
    for field in ("inputs", "revisions", "groupedSource", "cases"):
        if report["conditions"][field] != baseline[field]:
            raise ValueError(f"Unexpected build {field}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "reverse", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        runs = []
        for arm in ("parent", "candidate"):
            session.condition = arm
            grouped = arm == "candidate"
            capture("docker", "exec", session.container, "createdb", "-U", "postgres", arm)
            log = output / f"{arm}.log"
            pilot.run_scorer(session, port, build / arm, arm, log, "--diagnose", "--analyze")
            storage = storage_counts(session, arm, grouped=grouped, loads=2048, stops=5)
            command = ("docker", "exec", "-i", session.container, "psql", "-XqAt", "-U", "postgres",
                       "-d", arm, "-v", "ON_ERROR_STOP=1")
            # Read the opaque traversal ID once from v3. Use exactly that ID against both stores.
            if not grouped:
                source = capture(*command, "-c", "select distinct input_id from cohesive_root_dependencies "
                                 "where lookup='other'")
            result = run(*command, "-v", f"input={source}", "-v", f"grouped={grouped}", text=True,
                         input=(HERE / "reverse_plans.sql").read_text(), stdout=subprocess.PIPE)
            probes = [summarize(json.loads(line)) for line in result.stdout.splitlines()]
            runs.append(dict(arm=arm, storage=storage, probes=probes))
        files = ("reverse_plans.py", "reverse_plans.sql", "layout-diagnostics.json")
        session.report(dict(revisions=baseline["revisions"], mongoImageId=image, runs=runs,
                            inputs={name: sha(HERE / name) for name in files}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("build", type=Path, help="Trusted --grouped --scale --diagnose output directory")
    args = parser.parse_args()
    measure(args.output.resolve(), args.build.resolve())
