"""Time the two qualified twelve-input references on disposable databases."""
import argparse
import json
from pathlib import Path
import platform
import re
import subprocess

from qualify import BASE, HERE, build, pilot
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run


def sample(folder, port, mongo, database, *options):
    """Time one process and normalize macOS or GNU time's maximum resident size to bytes."""
    mac = platform.system() == "Darwin"
    log = folder.parent / f"{database}.log"
    with log.open("w") as stream:
        result = run("/usr/bin/time", "-l" if mac else "-v", "dotnet", "bin/Release/net10.0/LoadSearch.dll",
                     port, mongo, database, *options, cwd=folder, stdout=stream, stderr=subprocess.PIPE, text=True)
    log.with_suffix(".time").write_text(result.stderr)
    pattern = r"(\d+)\s+maximum resident set size" if mac else r"Maximum resident set size \(kbytes\): (\d+)"
    match = re.search(pattern, result.stderr)
    if not match or not int(match[1]):
        raise ValueError(f"Missing peak RSS for {database}")
    return dict(peakBytes=int(match[1]) * (1 if mac else 1024), samples=json.loads(log.read_text()))


def measure(output):
    """Alternate stack order across six pairs, retaining each fresh process's observations."""
    qualification = HERE / "qualified.json"
    for path, digest in read_json(qualification)["conditions"]["inputs"].items():
        if sha(BASE / path) != digest:
            raise ValueError(f"Requalify changed input {path}")
    arms = ("Conventional", "Cohesive")
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "widebench", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        for arm in arms:
            session.condition = arm
            build(output / arm, arm, benchmark=True)
        observations = []
        for index in range(6):
            for arm in reversed(arms) if index % 2 else arms:
                database = arm.lower() + str(index)
                session.condition = database
                capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
                data = sample(output / arm, session.port, port, database)
                observations.append(dict(arm=arm, pair=index, **data))
                print(database, flush=True)
        session.report(dict(mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            host=[platform.system(), platform.release(), platform.machine()],
                            qualification=sha(qualification), runner=sha(Path(__file__)),
                            workload=sha(HERE / "benchmark/Program.cs"), runs=observations))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    measure(parser.parse_args().output.resolve())
