"""Compare durable transaction sizes on fixed open-loop single-owner arrival schedules."""
import argparse
import json
from pathlib import Path
import shutil

from client_costs import PROGRAM
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

POLICIES = ((1, 0), (4, 0), (8, 0), (4, 5))
PROFILES = ((256, 0), (8, 32), (1, 4))


def build(output, builds, startup):
    """Compile the timed loop against the existing API and reuse the verified direct-owner runtime."""
    folder = output / "build"
    shutil.copytree(builds / "build-compiled/cohesive", folder,
                    ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
    program = folder / "scorer/Program.cs"
    reference = folder / "references/Cohesive.cs"
    sources = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"]["compiled"]
    if sha(program) != PROGRAM["compiled"] or sha(reference) != sources["references/Cohesive.cs"]:
        raise ValueError("Changed fixture or reference application")
    fixture, _ = program.read_text().split("// Appended to the staged Scale.cs fixture")
    program.write_text(fixture + (HERE / "BatchMoves.cs").read_text())
    substitute(reference, ("public Task InitializeAsync()", """public Task<long> Stage(NpgsqlTransaction tx, Stop before, Stop after)
        => view.ApplyInTransactionAsync(tx, before, after);

    public Task InitializeAsync()"""))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    target = output / "batch"
    target.mkdir()
    for name, digest in read_json(HERE / "owner-start.json")["conditions"]["host"].items():
        path = startup / "trial" / name
        if sha(path) != digest:
            raise ValueError(f"Changed runtime file {name}")
        shutil.copy(path, target)
    shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", target)
    return {p.name: sha(p) for p in sorted(target.iterdir())}


def schedule(session, client, shape, reverse):
    """Mirror policy order, retaining both directions and every observed transaction boundary."""
    name = shape + str(int(reverse))
    session.condition = name
    streams = []
    with worker(client, session, "27017", session.output / "batch", name, True) as process:
        print("run", file=process.stdin, flush=True)
        if response(process, name) != "on/on":
            raise pilot.VerdictError(name, "Missing durability or rollback verification")
        for index, (burst, period) in enumerate(PROFILES):
            order = POLICIES[index:] + POLICIES[:index]
            for cap, wait in (order[::-1] if reverse else order):
                for direction in ("out", "back"):
                    session.condition = f"{name}-{burst}-{cap}-{wait}-{direction}"
                    print(cap, wait, burst, period, direction, file=process.stdin, flush=True)
                    groups = json.loads(response(process, session.condition))
                    if groups[-1]["end"] != 256:
                        raise pilot.VerdictError(session.condition, "Incomplete delivery")
                    streams.append(dict(burst=burst, period=period, cap=cap, wait=wait,
                                        direction=direction, groups=groups))
            print(name, burst, flush=True)
        print("stop", file=process.stdin, flush=True)
        if process.wait(timeout=30):
            raise RuntimeError("Worker failed after verification")
    return dict(shape=shape, reverse=reverse, durability="on/on", rollbackVerified=True, streams=streams)


def measure(output, builds, startup):
    """Use pinned Linux containers with a single serial writer per fresh 100K-load store."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "batchmoves", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = build(output, builds, startup)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [schedule(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("batch_moves.py", "BatchMoves.cs", "owner-start.json", "optimized-pages.json",
                 "retirement-allocations.json", "client_costs.py", "linux_spin.py")
        session.report(dict(host=host, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "startup"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.startup.resolve())
