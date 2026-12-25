"""Compare four sequential SDK calls against one batch inside identical durable transactions."""
import argparse
import json
from pathlib import Path
import shutil

from indexed_sources import adapter_project
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run
from writer_moves import prepare

SDK = "c5726db3af78911f5550ca654f93f6b8542a177d"


def build(output, builds, startup, sdk):
    """Keep the writer fixture and controls, replacing the local shortcut with the published API."""
    host = prepare(output, builds, startup)
    project = adapter_project(output, sdk, SDK)
    archive = output / "targets.tar"
    run("git", "archive", "-o", archive, SDK, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", output / SDK)
    folder = output / "build"
    old = read_json(HERE / "retirement.json")["conditions"]["revision"]
    old_project = builds / "build-compiled" / old / project.relative_to(output / SDK)
    substitute(folder / "LoadSearch.csproj", (str(old_project), str(project)))
    substitute(folder / "references/Cohesive.cs",
               ("public Task InitializeAsync()", """public Task<long> Batch(NpgsqlTransaction tx, (Stop? Before, Stop? After)[] changes)
        => view.ApplyBatchInTransactionAsync(tx, changes);

    public Task InitializeAsync()"""))
    # Both modes submit every change. The old "fold" flag still selects the two-owner write oracle.
    substitute(folder / "scorer/Program.cs",
               ("int first, bool fold, bool reject", "int first, bool batch, bool reject"),
               ('''        HashSet<string>? seen = fold ? new(StringComparer.Ordinal) : null;
        for (int i = first; i < first + 4; i++)
        {
            if (before[i].LoadId != after[i].LoadId) throw new InvalidDataException("Owner move");
            if (seen != null && !seen.Add(after[i].LoadId)) continue;
            if (await views[worker].Stage(tx, before[i], after[i]) != 1)
                throw new InvalidDataException("Wrong affected count");
        }''', '''        if (batch)
        {
            (Stop? Before, Stop? After)[] changes = new (Stop?, Stop?)[4];
            for (int i = 0; i < changes.Length; i++)
                changes[i] = (before[first+i], after[first+i]);
            int expected = after[first].LoadId == after[first+2].LoadId ? 2 : 4;
            if (await views[worker].Batch(tx, changes) != expected)
                throw new InvalidDataException("Wrong distinct owner count");
        }
        else
        {
            for (int i = first; i < first + 4; i++)
                if (await views[worker].Stage(tx, before[i], after[i]) != 1)
                    throw new InvalidDataException("Wrong affected count");
        }'''),
               ('bool repeated = fields[1] != "unique", fold = fields[1] == "fold";',
                '''bool repeated = fields[1] == "repeat", batch = fields[3] == "batch";
    bool fold = repeated && batch;'''),
               ("await Commit(worker, 4*j, fold);", "await Commit(worker, 4*j, batch);"),
               ("calls != (fold ? 128 : 256)", "calls != (batch ? 64 : 256)"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    for name in ("LoadSearch.dll", "Cohesive.Adapters.Postgres.dll"):
        target = output / "batch" / name
        shutil.copy(folder / "bin/Release/net10.0" / name, target)
        host[name] = sha(target)
    return host


def compare(session, client, shape, reverse):
    """Mirror each policy pair and verify every four-notification group before continuing."""
    name = shape + str(int(reverse))
    session.condition = name
    streams = []
    with worker(client, session, "27017", session.output / "batch", name, True) as process:
        print("run", file=process.stdin, flush=True)
        if response(process, name) != "on/on":
            raise pilot.VerdictError(name, "Missing durability or safety checks")
        order = [(w, m, api) for w in (1, 2, 4) for m in ("unique", "repeat") for api in ("sequential", "batch")]
        for writers, mode, api in (order[::-1] if reverse else order):
            for direction in ("out", "back"):
                session.condition = f"{name}-{writers}-{mode}-{api}-{direction}"
                print(writers, mode, direction, api, file=process.stdin, flush=True)
                result = json.loads(response(process, session.condition))
                if len(result["groups"]) != 64:
                    raise pilot.VerdictError(session.condition, "Incomplete delivery")
                streams.append(dict(writers=writers, mode=mode, api=api, direction=direction, **result))
            print(name, writers, mode, api, flush=True)
        print("stop", file=process.stdin, flush=True)
        if process.wait(timeout=30):
            raise RuntimeError("Worker failed after verification")
    return dict(shape=shape, reverse=reverse, durability="on/on", streams=streams)


def measure(output, builds, startup, sdk):
    """Use one new adapter binary in both arms and retain the prior pinned Linux environment."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "sdkbatches", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = build(output, builds, startup, sdk)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [compare(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("sdk_batches.py", "writer_moves.py", "WriterMoves.cs", "batch_moves.py", "BatchMoves.cs",
                 "owner-start.json", "optimized-pages.json", "retirement-allocations.json", "retirement.json",
                 "client_costs.py", "linux_spin.py", "indexed_sources.py")
        session.report(dict(revision=SDK, host=host, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "startup", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.startup.resolve(), args.sdk.resolve())
