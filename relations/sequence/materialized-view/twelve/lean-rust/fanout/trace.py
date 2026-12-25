"""Measure grouped owner discovery from PostgreSQL execute logs outside the matched runs."""
import argparse
import json
from math import ceil
from pathlib import Path
import re
import shutil
import sys
import time

from cohesive_evals.evidence import dump, read_json, sha

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import measure

# Keep normalized timings and counts, never SQL parameters or log files.
DURATION = re.compile(r"^duration: ([0-9.]+) ms\s+(?:execute .*?|statement): (.*)", re.S)
COMMANDS = ("BEGIN ISOLATION", "COMMIT", "DECLARE cohesive_owners", "FETCH FORWARD",
            "SELECT root FROM public.cohesive_paged_groups", "WITH refreshed AS")


def events(session):
    """Read the worker's completed statements from the disposable server after exit."""
    command = ("docker", "exec", session.container)
    path = measure.capture(*command, "psql", "-XAtq", "-U", "postgres", "-c",
                           "select current_setting('data_directory')||'/'||pg_current_logfile('jsonlog')")
    # The collector may still be flushing. The final commit precedes disconnection.
    for _ in range(50):
        text = measure.capture(*command, "grep", "-E", "(execute .*|statement): (" + "|".join(COMMANDS) +
                               ")|disconnection:", path)
        records = [json.loads(line) for line in text.splitlines() if line.endswith("}")]
        pids = {row["pid"] for row in records if ": BEGIN ISOLATION LEVEL READ COMMITTED" in row["message"]}
        if len(pids) == 1:
            messages = [row["message"] for row in records if row["pid"] in pids]
            if any(msg.startswith("disconnection:") for msg in messages):
                return [match.groups() for msg in messages if (match := DURATION.match(msg))]
        time.sleep(.1)
    raise ValueError("Incomplete or ambiguous PostgreSQL delivery trace")


def deliveries(commands, workload, portal):
    """Verify each transaction against the independent owner count and retain phase times."""
    results = []
    active = None
    for value, sql in commands:
        if sql.startswith("BEGIN ISOLATION"):
            if active is not None:
                raise ValueError("Unexpected nested delivery")
            active = dict(openMs=[], readMs=[], combined=0)
        elif active is None:
            continue
        elif sql == "COMMIT":
            sample = workload[len(results)]
            pages = ceil(sample["roots"] / 50)
            reverse = sample["mode"] != "move"
            if (len(active["openMs"]) != int(portal and reverse)
                    or len(active["readMs"]) != (pages + 1 if reverse else 0)
                    or active["combined"] != (pages if portal else 0)):
                raise ValueError(f"Unexpected delivery commands for {sample}: {active}")
            results.append(dict(**sample, **active))
            active = None
        elif sql.startswith("DECLARE cohesive_owners NO SCROLL CURSOR FOR"):
            active["openMs"].append(float(value))
        elif ((portal and sql == "FETCH FORWARD 50 FROM cohesive_owners")
              or (not portal and sql.startswith("SELECT root FROM public.cohesive_paged_groups"))):
            active["readMs"].append(float(value))
        elif sql.startswith("WITH refreshed AS"):
            active["combined"] += 1
        else:
            raise ValueError("Unexpected owner command")
    if active or len(results) != len(workload):
        raise ValueError("Missing delivery")
    return results


def trace(stage, destination, shape, portal):
    """Replay the original worker, verifier and schedule alone with duration logging enabled."""
    report = read_json(stage / "report.json")
    data = report["conditions"]
    source = stage / "leanrust"
    release = data["leanrust"]["release"]
    if (not report["passed"] or sha(source / "resident") != release["resident"]
            or sha(source / "view.cohesive") != data["leanrust"]["staged"]["artifact"]
            or sha(source / "bin/Release/net10.0/LoadSearch.dll") != data["assemblies"]["leanrust"]):
        raise ValueError("Unqualified worker")
    opts = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on",
            "-c", "logging_collector=on", "-c", "log_destination=jsonlog", "-c", "log_rotation_age=0",
            "-c", "log_rotation_size=0", "-c", "log_min_duration_statement=0",
            "-c", "log_parameter_max_length=0", "-c", "log_disconnections=on")
    with measure.verification_run(destination, "fanout", measure.pilot.VerdictError, server_args=opts) as session:
        folder = destination / "leanrust"
        shutil.copytree(source, folder)
        name = shape + "leanrust"
        schedule = [r["samples"] for r in data["runs"] if r["arm"] == "leanrust" and r["shape"] == shape]
        workload = []
        with (measure.pilot.mongo(session) as (port, image),
              measure.worker(session, port, folder, name, True) as process):
            if report["postgresImageId"] != session.image_id or data["mongoImageId"] != image:
                raise ValueError("Changed database images")
            measure.setup_indexes(session, name)
            for step, expected in enumerate(schedule):
                session.condition = f"{shape}-{step}"
                print("run", file=process.stdin, flush=True)
                samples = json.loads(measure.response(process, session.condition))
                for a, b in zip(samples, expected, strict=True):
                    if (a["mode"], a["roots"]) != (b["mode"], b["roots"]):
                        raise ValueError("Changed owner count or operation")
                    if a["mode"] != "rebuild":
                        workload.append(dict(mode=a["mode"], roots=a["roots"]))
            if process.wait(timeout=30):
                raise RuntimeError("Unsuccessful worker exit")
        commands = events(session)
        dump(destination / "observations.json", dict(commands=commands, workload=workload))
        observed = deliveries(commands, workload, portal)
        session.report(dict(artifact=data["leanrust"]["staged"]["artifact"], resident=release["resident"],
                            mongo=image, fixture=data["assemblies"]["leanrust"], shape=shape, samples=observed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path, help="completed grouped/timed directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("shape", choices=["flat", "skew"])
    parser.add_argument("--portal", action="store_true")
    args = parser.parse_args()
    trace(args.stage.resolve(), args.output.resolve(), args.shape, args.portal)
