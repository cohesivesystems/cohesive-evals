"""Time a disposable insert-only path for proven new, source-only Load Search generations."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from indexed_sources import adapter_project
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run


def trial(output, sdk, revision):
    """Keep the conflict clause on resumed scans, replays and live updates in the trial adapter."""
    project = adapter_project(output, sdk, revision)
    archive = output / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", output / revision)
    substitute(project.with_name("PostgresRootedView.cs"),
               ("enum WriteMode { Scan,", "enum WriteMode { FreshScan, Scan,"),
               ("var (generation, cursor) = await BeginBuild(ct);",
                "var proposed = Guid.NewGuid(); var (generation, cursor) = await BeginBuild(proposed, ct);"),
               ("Scan(generation, cursor, WriteMode.Scan, ct)",
                "Scan(generation, cursor, sourceOnlyStore && proposed == generation ? WriteMode.FreshScan : WriteMode.Scan, ct)"),
               ("BeginBuild(CancellationToken ct)", "BeginBuild(Guid proposed, CancellationToken ct)"),
               ("Guid.NewGuid(), view, revision, JsonSerializer.Serialize(lookupRoutes)",
                "proposed, view, revision, JsonSerializer.Serialize(lookupRoutes)"),
               ("on conflict (scope, root) do update set body=excluded.body",
                '{(mode == WriteMode.FreshScan ? "" : "on conflict (scope, root) do update set body=excluded.body")}'),
               ("var advance = mode == WriteMode.Scan ?", "var advance = mode is WriteMode.Scan or WriteMode.FreshScan ?"))
    run("dotnet", "build", project, "-c", "Release", "-p:NuGetAudit=false")
    return project.parent / "bin/Release/net10.0/Cohesive.Adapters.Postgres.dll"


def observe(process, name, arm):
    """Check the actual document statement and retain server counters for a verified first build."""
    print("run", file=process.stdin, flush=True)
    sample, = json.loads(response(process, name))
    if process.wait(timeout=30) or sample["mode"] != "rebuild" or sample["roots"] != 100000:
        raise ValueError("Incomplete first publication")
    costs = sample.pop("costs")
    write, = [c for c in costs if "jsonb_to_recordset" in c["query"]]
    if ("on conflict" in write["query"]) != (arm == "baseline") or (write["calls"], write["rows"]) != (2000, 100000):
        raise ValueError("Wrong document persistence path")
    sample.update(arm=arm, sqlMs=sum(c["execMs"] for c in costs), write=write,
                  wal=sum(c["walBytes"] for c in costs), calls=sum(c["calls"] for c in costs))
    return sample


def measure(output, clients, sdk):
    """Run six skewed pairs, alternating order with fresh clients, databases and verified hosts."""
    prior = read_json(HERE / "client-costs.json")
    baseline = prior["conditions"]
    files = read_json(HERE / "page-collections.json")["conditions"]["hosts"]["compiled"].copy()
    files["LoadSearch.dll"] = baseline["hosts"]["compiled"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "freshscan", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        adapter = trial(output, sdk, baseline["revision"])
        arms = ("baseline", "trial")
        for arm in arms:
            target = output / arm
            target.mkdir()
            for name, digest in files.items():
                source = clients / "compiled" / name
                if sha(source) != digest:
                    raise ValueError(f"Unexpected host input {name}")
                shutil.copy(source, target)
        shutil.copy(adapter, output / "trial")
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(6):
                with ExitStack() as stack:
                    workers = {}
                    for arm in (arms if batch % 2 == 0 else arms[::-1]):
                        name = f"skew{batch}{arm}"
                        session.condition = name
                        workers[arm] = stack.enter_context(worker(client, session, "27017", output / arm, name, True))
                    for arm, process in workers.items():
                        session.condition = f"skew{batch}{arm}"
                        sample = observe(process, session.condition, arm)
                        runs.append(dict(batch=batch, **sample))
                        print(session.condition, round(sample["ms"]), round(sample["write"]["execMs"]), flush=True)
        paths = ("fresh_scan.py", "client-costs.json", "page-collections.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], adapter=sha(adapter),
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.clients.resolve(), args.sdk.resolve())
