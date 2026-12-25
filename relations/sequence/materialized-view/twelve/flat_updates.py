"""Replay the flat seven-change cycle with both SDKs in balanced orders on fresh Linux stores."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

BUILDS = 5
WARM = 4
CYCLES = 48
LIBRARY = "Cohesive.Relations.dll"


def stage(output, builds, clients, hosts):
    """Extend only the cycle count and add per-operation collection counts to the verified client."""
    source = builds / "build-compiled/cohesive"
    folder = output / "build"
    shutil.copytree(source, folder, ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
    if sha(folder / "references/Cohesive.cs") != read_json(HERE / "retirement-allocations.json")[
            "conditions"]["hosts"]["compiled"]["references/Cohesive.cs"]:
        raise ValueError("Changed application binding")
    substitute(folder / "scorer/Program.cs",
               ("cycles = 12", f"cycles = {WARM + CYCLES}"),
               ("var timer = Stopwatch.StartNew();", """int gen0 = GC.CollectionCount(0), gen2 = GC.CollectionCount(2);
    var timer = Stopwatch.StartNew();"""),
               ("timer.Stop();", """timer.Stop();
    gen0 = GC.CollectionCount(0) - gen0;
    gen2 = GC.CollectionCount(2) - gen2;"""),
               ("allocated, userMs, kernelMs, costs", "allocated, userMs, kernelMs, gen0, gen2, costs"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    for name in ("cohesive", "compiled"):
        target = output / name
        target.mkdir()
        for file, digest in hosts[name].items():
            path = clients / name / file
            if sha(path) != digest:
                raise ValueError(f"Changed input {path}")
            shutil.copy(path, target)
        shutil.copy(folder / "bin/Release/net10.0/LoadSearch.dll", target)
    return sha(output / "compiled/LoadSearch.dll")


def compact(sample, statements, profiles):
    """Deduplicate SQL counts while retaining server time, writes, reverse reads and commit separately."""
    costs = sample.pop("costs")
    timing = {}
    counts = []
    for cost in costs:
        query = cost["query"].replace("cohesive_root_source_documents", "cohesive_root_documents")
        index = statements.index(query)
        counts.append((index, cost["calls"], cost["rows"]))
        timing[index] = cost["execMs"]
    profile = sorted(counts)
    if profile not in profiles:
        profiles.append(profile)
    sample.update(profile=profiles.index(profile), sqlMs=sum(timing.values()), writeMs=timing[16],
                  commitMs=timing[1], reverseMs=timing.get(34, 0) + timing.get(36, 0))


def paired(session, client, arms, batch, statements, profiles):
    """Run only one worker at a time, reversing every position in the second batch."""
    runs = []
    with ExitStack() as stack:
        workers = {}
        for arm in arms:
            session.condition = f"flat{batch}{arm}"
            workers[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm,
                                                      session.condition, True))
        for step in range(BUILDS + WARM + CYCLES):
            pair = []
            for arm in (arms if step % 4 in (0, 3) else reversed(arms)):
                session.condition = f"{batch}-{step}-{arm}"
                process = workers[arm]
                print("run", file=process.stdin, flush=True)
                samples = json.loads(response(process, session.condition))
                if len(samples) != (1 if step < BUILDS else 7):
                    raise ValueError("Incomplete workload")
                for sample in samples:
                    compact(sample, statements, profiles)
                pair.append(dict(batch=batch, step=step, arm=arm, samples=samples))
            for a, b in zip(pair[0]["samples"], pair[1]["samples"], strict=True):
                if (a["mode"], a["roots"], a["profile"]) != (b["mode"], b["roots"], b["profile"]):
                    raise pilot.VerdictError(session.condition, "Unmatched operations or SQL traffic")
            runs.extend(pair)
            print(session.condition, [round(r["samples"][-1]["ms"], 2) for r in pair], flush=True)
        for process in workers.values():
            if process.wait(timeout=30):
                raise ValueError("Verifier failed")
    return runs


def measure(output, builds, clients):
    """Confirm pinned images and replay the same flat data twice, including all five publications."""
    prior = read_json(HERE / "page-collections.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "flatupdates", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = stage(output, builds, clients, baseline["hosts"])
        profiles = []
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Thread pool override")
            for batch, arms in enumerate((("cohesive", "compiled"), ("compiled", "cohesive"))):
                runs.extend(paired(session, client, arms, batch, statements, profiles))
        paths = ("flat_updates.py", "page-collections.json", "current-overlap.json", "retirement-allocations.json",
                 "linux_spin.py")
        session.report(dict(parent=baseline["parent"], revision=baseline["revision"], host=host,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, profiles=profiles,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("clients", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve())
