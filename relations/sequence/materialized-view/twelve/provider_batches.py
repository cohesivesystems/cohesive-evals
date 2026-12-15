"""Separate the effect of batching live metadata from overlap of independent providers."""
import argparse
from contextlib import ExitStack
from itertools import permutations
import json
from pathlib import Path

from child_latency import response, worker
from indexed_sources import HERE, compile_sdk, pilot, prepare
from ordinal_latency import compact, instrument
from persistence import rebuild
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

REVISIONS = {"parent": "09d43c18f17364e08186902814db19961992dc80",
             "candidate": "0e36a285babc18c475095422125cfccd0816e829"}
ARMS = (*REVISIONS, "overlap")
ORDERS = tuple(permutations(ARMS))


def overlap(folder):
    """Change only the concurrency limit on the staged twelve-input reference."""
    binding = folder / "references/Cohesive.cs"
    substitute(binding, ("Dependencies: 1200)", "Dependencies: 1200, ConcurrentReads: 4)"))
    return sha(binding)


def qualify_overlap(session, port, output, adapter, cases):
    """Check the opt-in binding with the original scorer and both omitted deliveries."""
    grade = output / "grade"
    digest = overlap(grade)
    # Concurrent Mongo callbacks append evidence to the same list. Read only after Apply returns.
    substitute(grade / "scorer/Probe.cs", ("Facilities.Add(", "lock (Facilities) Facilities.Add("))
    folder = output / "overlap-checks"
    compile_sdk(folder, grade, adapter)
    for mode in ("reference", "drop-type", "drop-move"):
        key = mode.replace("-", "_")
        database = "overlap_" + key
        session.condition = database
        capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
        log = folder / (key + ".log")
        pilot.run_scorer(session, port, folder, database, log, mode)
        cases[database] = read_json(log)
        if cases[database] != cases["parent_" + key]:
            raise pilot.VerdictError(database, str(cases[database]))
    return digest


def counters(program):
    """Observe driver calls only on the last cycle and snapshot before querying SQL statistics."""
    substitute(program,
               ("builds = 5, cycles = 12", "builds = 1, cycles = 31"),
               ("using MongoDB.Driver;", "using MongoDB.Driver;\nusing MongoDB.Driver.Core.Events;"),
               ("await using var operators = NpgsqlDataSource.Create(connection);", """
int commands = 0, batches = 0, batched = 0, finds = 0, more = 0;
using var listener = new ActivityListener
{
    ShouldListenTo = source => source.Name == "Npgsql",
    Sample = (ref ActivityCreationOptions<ActivityContext> _) => ActivitySamplingResult.AllData
};
var builder = new NpgsqlDataSourceBuilder(connection);
builder.ConfigureTracing(t => t
    .ConfigureCommandEnrichmentCallback((_, _) => commands++)
    .ConfigureBatchEnrichmentCallback((_, batch) => { batches++; batched += batch.BatchCommands.Count; }));
await using var operators = builder.Build();"""),
               ('using var mongo = new MongoClient($"mongodb://127.0.0.1:{args[1]}");', """
var settings = MongoClientSettings.FromConnectionString($"mongodb://127.0.0.1:{args[1]}");
bool diagnose = false;
settings.ClusterConfigurator = cluster => cluster.Subscribe<CommandStartedEvent>(e =>
{
    if (!diagnose) return;
    if (e.CommandName == "find") Interlocked.Increment(ref finds);
    if (e.CommandName == "getMore") Interlocked.Increment(ref more);
});
using var mongo = new MongoClient(settings);"""),
               ("    results.Clear();", """    if (step == builds + cycles - 1)
    {
        diagnose = true;
        ActivitySource.AddActivityListener(listener);
    }
    results.Clear();"""),
               ("    var timer = Stopwatch.StartNew();", """    commands = batches = batched = finds = more = 0;
    PageLatency.Begin();
    var timer = Stopwatch.StartNew();"""),
               ("    timer.Stop();", """    timer.Stop();
    var timing = PageLatency.Snapshot();
    var driver = diagnose ? new { commands, batches, batched, finds, more } : null;"""),
               ("allocated, costs });", "allocated, costs, timing, driver });"))


def stage(session, port, output, sdk):
    """Qualify before adding elapsed-time probes to disposable SDK trees."""
    cases, bindings = prepare(session, port, output, sdk, REVISIONS)
    adapter = output / REVISIONS["candidate"] / "src/adapters/Cohesive.Adapters.Postgres"
    project = adapter / "Cohesive.Adapters.Postgres.csproj"
    session.condition = "build"
    bindings["overlap"] = qualify_overlap(session, port, output, project, cases)
    session.condition = "build"
    for arm, revision in REVISIONS.items():
        root = output / revision
        instrument(root, root / "src/adapters/Cohesive.Adapters.Postgres")
        counters(output / arm / "scorer/Program.cs")
        rebuild(output / arm, arm + "-timed")
    workload = output / "workload"
    if overlap(workload) != bindings["overlap"]:
        raise ValueError("Measured overlap binding differs from qualification")
    counters(workload / "scorer/Program.cs")
    compile_sdk(output / "overlap", workload, project)
    return cases, bindings


def trial(session, port, output, index):
    """Rotate startup and cycle order. Each block of six cycles covers all permutations."""
    with ExitStack() as stack:
        processes = {}
        for arm in ARMS[index:] + ARMS[:index]:
            session.condition = f"flat{index}{arm}"
            processes[arm] = stack.enter_context(worker(session, port, output / arm, session.condition, True))
        for cycle in range(-1, 31):
            order = processes if cycle == -1 else ORDERS[(cycle + index * 2) % len(ORDERS)]
            for arm in order:
                session.condition = f"{index}-{cycle}-{arm}"
                process = processes[arm]
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                if len(samples) != (1 if cycle == -1 else 7):
                    raise ValueError("Incomplete cycle")
                print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
                yield dict(trial=index, cycle=cycle, arm=arm, samples=[compact(s) for s in samples])
        for process in processes.values():
            if process.wait(timeout=30):
                raise ValueError("Worker failed after verification")


def measure(output, sdk):
    """Retain the complete flat histories and the independent diagnostic cycles."""
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "providers", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        cases, bindings = stage(session, port, output, sdk)
        runs = [step for index in range(3) for step in trial(session, port, output, index)]
        paths = ("provider_batches.py", "ordinal_latency.py", "indexed_sources.py", "persistence.py",
                 "child_latency.py", "reference_scale.py", "scale_cycles.py", "PageLatency.cs", "Scale.cs",
                 "ScaleCycles.cs", "RebuildCosts.cs", "qualified.json", "compare.py", "typescript_compare.py", "qualify.py")
        session.report(dict(revisions=REVISIONS, bindings=bindings, cases=cases, mongoImageId=image,
                            dotnet=capture("dotnet", "--version"), inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
