"""Compare conventional and SDK Stop batches on saturated and paced durable streams."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from client_costs import ARMS, stage
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

SIZES = (4, 8, 16, 32, 64)
LENGTH = 4096
CONVENTIONAL = """public async Task<long> ApplyBatchAsync<T>(IReadOnlyList<(T? Before, T? After)> changes)
        where T : class
    {
        await using var tx = await sql.BeginTransactionAsync(System.Data.IsolationLevel.ReadCommitted);
        var scope = await Published();
        var owners = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (before, after) in changes)
        {
            if (before == null && after == null) throw new ArgumentException("Missing images");
            if (before != null) owners.Add(Owner(before));
            if (after != null) owners.Add(Owner(after));
        }
        foreach (var page in owners.Chunk(size))
            await Replace(scope, page);
        await tx.CommitAsync();
        return owners.Count;
    }"""


def build(output, builds, clients, sdk_run, baseline):
    """Verify the original hosts, compile one common fixture and pin the measured adapter."""
    stage(output, builds, clients, baseline["hosts"])
    sdk = read_json(HERE / "sdk-batches.json")["conditions"]
    old = read_json(HERE / "retirement.json")["conditions"]["revision"]
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        program = folder / "scorer/Program.cs"
        prefix, _ = program.read_text().split("// Appended to the staged Scale.cs fixture")
        program.write_text(prefix + (HERE / "BatchSizes.cs").read_text())
        reference = folder / f"references/{variant}.cs"
        if arm == "conventional":
            substitute(reference, ("public Task InitializeAsync()", CONVENTIONAL + "\n\n    public Task InitializeAsync()"))
        else:
            substitute(folder / "LoadSearch.csproj",
                       (str(builds / folder.name / old), str(sdk_run / sdk["revision"])))
            substitute(reference, ("public Task InitializeAsync()", """public Task<long> ApplyBatchAsync<T>(IReadOnlyList<(T? Before, T? After)> changes)
        where T : class => view.ApplyBatchAsync(changes);

    public Task InitializeAsync()"""))
            adapter = "Cohesive.Adapters.Postgres.dll"
            if sha(sdk_run / "batch" / adapter) != sdk["host"][adapter]:
                raise ValueError("Changed SDK batch adapter")
            shutil.copy(sdk_run / "batch" / adapter, output / arm)
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", output / arm)
    return {arm: {p.name: sha(p) for p in sorted((output / arm).iterdir())} for arm in ARMS}


def pair(session, client, shape, reverse):
    """Keep stores warm and alternate client order, mirroring size and workload order on fresh stores."""
    streams = []
    with ExitStack() as stack:
        processes = {}
        for arm in (ARMS[::-1] if reverse else ARMS):
            name = shape + str(int(reverse)) + arm
            session.condition = name
            process = stack.enter_context(worker(client, session, "27017", session.output / arm, name, True))
            print("run", file=process.stdin, flush=True)
            if response(process, name) != "on/on":
                raise pilot.VerdictError(name, "Missing rollback or durability verification")
            processes[arm] = process
        order = [(size, roots, rate) for size in SIZES for roots in (1, 2) for rate in (0, 2000)]
        for index, (size, per_root, rate) in enumerate(order[::-1] if reverse else order):
            samples = {}
            for arm in (ARMS[::-1] if index % 2 else ARMS):
                session.condition = f"{shape}-{reverse}-{arm}-{size}-{per_root}-{rate}"
                process = processes[arm]
                print(size, per_root, rate, LENGTH, file=process.stdin, flush=True)
                result = json.loads(response(process, session.condition))
                if len(result["finishes"]) * size != LENGTH:
                    raise pilot.VerdictError(session.condition, "Incomplete stream")
                samples[arm] = result
            streams.append(dict(size=size, perRoot=per_root, rate=rate, samples=samples))
            print(shape, reverse, size, per_root, rate, flush=True)
        for process in processes.values():
            print("stop", file=process.stdin, flush=True)
            if process.wait(timeout=30):
                raise RuntimeError("Worker failed after verification")
    return dict(shape=shape, reverse=reverse, streams=streams)


def measure(output, builds, clients, sdk_run):
    """Run one writer at a time in pinned Linux containers and archive raw group times."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "batchsizes", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = build(output, builds, clients, sdk_run, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [pair(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("batch_sizes.py", "BatchSizes.cs", "client_costs.py", "linux_spin.py", "sdk-batches.json",
                 "optimized-pages.json", "retirement-allocations.json", "retirement.json")
        session.report(dict(hosts=hosts, length=LENGTH, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk_run"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk_run.resolve())
