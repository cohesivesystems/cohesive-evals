"""Measure the first flat publication on the original schema with a longer deadline."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import select

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from measure import ARMS, HERE, pilot, response, sources, worker

TIMEOUT = 1200


def stock(indexed, output):
    """Reuse the very same binaries for a fresh publication without supplemental indexes."""
    reference = read_json(indexed / "report.json")
    data = reference["conditions"]
    if not reference["passed"] or data["inputs"] != sources():
        raise ValueError("Expected a matching completed three-arm run")
    for arm in ARMS:
        if sha(indexed / arm / "bin/Release/net10.0/LoadSearch.dll") != data["assemblies"][arm]:
            raise ValueError("Changed benchmark assembly")
    if (sha(indexed / "leanrust/resident") != data["leanrust"]["release"]["resident"]
            or sha(indexed / "leanrust/view.cohesive") != data["leanrust"]["staged"]["artifact"]):
        raise ValueError("Changed worker or model")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "stock", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image), ExitStack() as stack:
        if session.image_id != reference["postgresImageId"] or image != data["mongoImageId"]:
            raise ValueError("Changed database images")
        # The shared worker automatically reaps each process parked at its next barrier.
        processes = {}
        for arm in ARMS:
            session.condition = "stage-" + arm
            # Distinct database names keep stderr separate from the indexed logs.
            processes[arm] = stack.enter_context(worker(session, port, indexed / arm, "stock" + arm, True))
        samples = {}
        for arm, process in processes.items():
            session.condition = arm
            print("run", file=process.stdin, flush=True)
            if not select.select([process.stdout], [], [], TIMEOUT)[0]:
                raise TimeoutError(arm)
            sample, = json.loads(response(process, arm))
            if sample["mode"] != "rebuild" or sample["roots"] != 100000:
                raise pilot.VerdictError("unexpected publication", arm)
            sample.pop("allocated")
            samples[arm] = sample
            print(arm, round(sample["ms"], 2), flush=True)
        session.report(dict(mongoImageId=image, timeout=TIMEOUT, runner=sha(HERE / "stock.py"),
                            indexed=sha(indexed / "report.json"), samples=samples))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("indexed", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stock(args.indexed.resolve(), args.output.resolve())
