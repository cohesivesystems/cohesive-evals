"""Interleave 100K rebuild phases and verified mixed changes on the qualified grouped SDKs."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from child_latency import response, stage, worker
from compare import HERE, pilot
from persistence import rebuild
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

BUILDS = 5
CYCLES = 12


def prepare(output, sdk, pair):
    """Instrument only archived sources and reuse the seeded scale fixture and exact verifier."""
    stage(output, sdk, pair, control=False)
    fixture, marker, _ = (HERE / "Scale.cs").read_text().partition("var probe = new GenerationProbe")
    if not marker:
        raise ValueError("Missing scale verifier boundary")
    for arm in pair["revisions"]:
        folder = output / arm
        scorer = folder / "scorer"
        program = scorer / "Program.cs"
        program.write_text(fixture + (HERE / "ScaleCycles.cs").read_text())
        substitute(program,
                   ("int count = int.Parse(args[3]), builds = int.Parse(args[5]);",
                    f"const int count = 100000, builds = {BUILDS}, cycles = {CYCLES};"),
                   ('args[4] == "skew"', 'args[2].StartsWith("skew")'))
        for name in ("GenerationProbe.cs", "RebuildCosts.cs"):
            shutil.copy(HERE / name, scorer)
        view = output / (arm + "-sdk/src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs")
        substitute(view, ("await retire.ExecuteNonQueryAsync(ct);", '''PageLatency.End("control");
        await retire.ExecuteNonQueryAsync(ct);
        PageLatency.End("retire");'''))
        if arm == "candidate":
            substitute(view, ("await RefreshDependencyStatistics(ct);", '''{
                    PageLatency.End("control");
                    await RefreshDependencyStatistics(ct);
                    PageLatency.End("statistics");
                }'''))
        rebuild(folder, arm + "-cycle")


def compact(sample):
    """Retain storage and lookup costs separately from non-overlapping client timing phases."""
    costs = sample["trace"].pop("costs")
    for cost in costs:
        sql = cost.pop("query").lower()
        if sql.startswith("analyze"):
            key = "statistics"
        elif "cohesive_root_dependencies" in sql:
            key = "dependency" if "insert into" in sql else "reverse"
        elif "cohesive_root_documents" in sql:
            key = "document"
        elif sql.startswith("delete from") and "cohesive_root_generations" in sql:
            key = "retire"
        elif sql == "commit":
            key = "commit"
        else:
            continue
        if key in sample["trace"]:
            raise ValueError(f"Ambiguous statement category {key}")
        sample["trace"][key] = cost


def paired_steps(session, port, output, arms):
    """Alternate verified steps on isolated databases, keeping the other process parked."""
    runs = []
    for index, shape in enumerate(("flat", "skew")):
        with ExitStack() as stack:
            processes = {}
            for arm in arms:
                session.condition = shape + arm
                processes[arm] = stack.enter_context(worker(session, port, output / arm, shape + arm, True))
            for step in range(BUILDS + CYCLES):
                for arm in (processes if (step + index) % 2 == 0 else reversed(processes)):
                    session.condition = f"{shape}-{arm}-{step}"
                    process = processes[arm]
                    print("run", file=process.stdin, flush=True)
                    samples = json.loads(response(process, session.condition))
                    if len(samples) != (1 if step < BUILDS else 7):
                        raise ValueError("Incomplete cycle")
                    runs.append(dict(shape=shape, arm=arm, step=step, samples=samples))
                    print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
            for process in processes.values():
                if process.wait(timeout=30):
                    raise ValueError("Scorer exited unsuccessfully")
    return runs


def measure(output, sdk):
    """Rotate first position across steps and distributions while the other SDK stays idle."""
    pair = read_json(HERE / "refresh-qualification.json")["conditions"]
    for name in ("scale.json", "refresh-scale.json"):
        for path, digest in read_json(HERE / name)["conditions"]["inputs"].items():
            if sha(HERE / path) != digest:
                raise ValueError(f"Unexpected fixture version {path}")
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "cycles", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, pair)
        runs = paired_steps(session, port, output, ("parent", "candidate"))
        for item in runs:
            for sample in item["samples"]:
                compact(sample)
        paths = ("scale_cycles.py", "ScaleCycles.cs", "Scale.cs", "PageLatency.cs", "GenerationProbe.cs",
                 "RebuildCosts.cs", "refresh-scale.json", "scale.json", "child_latency.py", "persistence.py")
        session.report(dict(revisions=pair["revisions"], mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
