"""Check whether a specific statistics history reproduces the earlier reverse lookup costs."""
import argparse
import json
from pathlib import Path

from compare import HERE, pilot
from lookup_probe import instrument, summarize
from persistence import prepare, rebuild
from scale import history
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def measure(output, sdk):
    """Fix automatic maintenance on one disposable table and vary when statistics were collected."""
    probe = read_json(HERE / "lookup-probe.json")["conditions"]
    for report in (probe, read_json(HERE / "scale.json")["conditions"]):
        for path, digest in report["inputs"].items():
            if sha(HERE / path) != digest:
                raise ValueError(f"Changed diagnostic input {path}")
    grouped = read_json(HERE / "children-comparison.json")["conditions"]["groupedSource"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "statistics", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, probe["revision"], grouped)
        folder = output / "candidate"
        instrument(folder)
        # Recreate two plausible planner states without depending on autovacuum timing.
        # No maintenance setting is changed outside the disposable fixture.
        substitute(folder / "scorer/Program.cs",
                   ("await inspect.Initialize();", """await inspect.Initialize();
await Exec("alter table cohesive_root_dependencies set (autovacuum_enabled=false)");"""),
                   ('    await Measure("rare",', '''    if (i == 0 && !skew) await Exec("analyze cohesive_root_dependencies");
    await Measure("rare",'''))
        rebuild(folder, "statistics")
        statements = {}
        runs = []
        for shape in ("flat", "skew"):
            data = history(session, port, output, 100000, shape, 3, statements)
            lines = (folder / f"{shape}100000.plans").read_text().splitlines()
            probes = [summarize(json.loads(line)) for line in lines]
            if len(probes) != 13:
                raise ValueError("Missing control")
            runs.append(dict(shape=shape, probes=probes, samples=data["samples"]))
        paths = ("lookup_statistics.py", "lookup-probe.json")
        session.report(dict(revision=probe["revision"], mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
