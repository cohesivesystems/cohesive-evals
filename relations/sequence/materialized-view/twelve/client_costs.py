"""Compare first skewed publications and sustained flat changes on the verified Linux hosts."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

ARMS = ("conventional", "compiled")


# Original retirement timing hosts, before the allocation tracer rewrites Program.cs.
PROGRAM = {
    "conventional": "0cba4212f50e62d7f254aba3a20f0b2d0ba139cda74f664df4550c720bf49150",
    "compiled": "caf8c3935313c4804673c8665adfd003393d2ff57b266ab4af8c09bf76ec88d2",
}


def stage(output, builds, clients, manifests):
    """Verify the original sources and runtime files, replacing only the measuring executable."""
    hashes = {}
    sources = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"]
    for arm, variant in zip(ARMS, ("Conventional", "Cohesive"), strict=True):
        folder = output / ("build-" + arm)
        shutil.copytree(builds / folder.name / variant.lower(), folder,
                        ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
        for path in ("scorer/Program.cs", f"references/{variant}.cs"):
            expected = PROGRAM[arm] if path == "scorer/Program.cs" else sources[arm][path]
            if sha(folder / path) != expected:
                raise ValueError(f"Changed input {path}")
        substitute(folder / "scorer/Program.cs",
                   ("const int count = 100000, builds = 5, cycles = 12;", """const int count = 100000;
int builds = args[2].StartsWith("skew") ? 1 : 5;
int cycles = builds == 1 ? 0 : 52;"""),
                   ("var timer = Stopwatch.StartNew();", """var jit = System.Runtime.JitInfo.GetCompilationTime();
    var pause = GC.GetTotalPauseDuration();
    long items = ThreadPool.CompletedWorkItemCount;
    var timer = Stopwatch.StartNew();"""),
                   ("timer.Stop();", """timer.Stop();
    items = ThreadPool.CompletedWorkItemCount - items;
    var pauseMs = (GC.GetTotalPauseDuration() - pause).TotalMilliseconds;
    var jitMs = (System.Runtime.JitInfo.GetCompilationTime() - jit).TotalMilliseconds;"""),
                   ("allocated, userMs, kernelMs, costs", "allocated, userMs, kernelMs, jitMs, pauseMs, items, costs"))
        run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
        target = output / arm
        target.mkdir()
        for file, digest in manifests[arm].items():
            path = clients / arm / file
            if sha(path) != digest:
                raise ValueError(f"Changed runtime file {path}")
            shutil.copy(path, target)
        shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", target)
        hashes[arm] = sha(target / "LoadSearch.dll")
    return hashes


def summarize(sample, statements):
    """Keep server execution, traffic and WAL totals without repeating query text."""
    costs = sample.pop("costs")
    times = {}
    for cost in costs:
        query = cost["query"].replace("cohesive_root_source_documents", "cohesive_root_documents")
        # The optimized generation scan omits the conflict clause. This
        # aggregate combines both forms, while the full comparison keeps IDs.
        key = 16 if query == statements[16].split("\non conflict")[0] else statements.index(query)
        times[key] = times.get(key, 0) + cost["execMs"]
    sample.update(sqlMs=sum(times.values()), writeMs=sum(times.get(i, 0) for i in (5, 16)),
                  calls=sum(c["calls"] for c in costs), rows=sum(c["rows"] for c in costs),
                  wal=sum(c["walBytes"] for c in costs))


def pair(session, client, shape, batch, statements):
    """Set up both fresh stores before timing and reverse starting positions in adjacent batches."""
    runs = []
    arms = ARMS if batch % 2 == 0 else ARMS[::-1]
    with ExitStack() as stack:
        workers = {}
        for arm in arms:
            session.condition = f"{shape}{batch}{arm}"
            workers[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm,
                                                      session.condition, True))
        for step in range(1 if shape == "skew" else 57):
            targets = []
            for arm in (arms if step % 4 in (0, 3) else arms[::-1]):
                session.condition = f"{shape}{batch}{arm}-{step}"
                process = workers[arm]
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                for sample in samples:
                    summarize(sample, statements)
                targets.append([(s["mode"], s["roots"]) for s in samples])
                runs.append(dict(shape=shape, batch=batch, step=step, arm=arm, samples=samples))
                print(session.condition, round(sum(s["ms"] for s in samples), 2), flush=True)
            if targets[0] != targets[1] or len(targets[0]) != (1 if step < 5 else 7):
                raise pilot.VerdictError(session.condition, "Different workload")
        for process in workers.values():
            if process.wait(timeout=30):
                raise ValueError("Verifier failed")
    return runs


def measure(output, builds, clients, optimized=False):
    """Run balanced fresh processes on the pinned images and record evidence with host hashes."""
    source = "optimized-pages.json" if optimized else "page-collections.json"
    prior = read_json(HERE / source)
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "clientcosts", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = stage(output, builds, clients, baseline["hosts"])
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Thread pool override")
            for shape, batches in (("skew", 6), ("flat", 2)):
                for batch in range(batches):
                    runs.extend(pair(session, client, shape, batch, statements))
        paths = ("client_costs.py", source, "current-overlap.json",
                 "retirement-allocations.json", "linux_spin.py")
        session.report(dict(revision=baseline["revision"], hosts=hosts,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("clients", type=Path)
    parser.add_argument("--optimized", action="store_true", help="Use the optimized page comparison hosts")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.optimized)
