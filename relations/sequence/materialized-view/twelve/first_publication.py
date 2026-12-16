"""Repeat initial publications on both SDKs using fresh processes and stores."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from client_costs import PROGRAM, summarize
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run
from skew_tail import admit, idle, ticks

ARMS = ("conventional", "cohesive", "compiled")


def prepare(output, builds, clients, manifests, variant, arms):
    """Shorten the verified timing program to one build and preserve both SDK runtimes."""
    key = arms[-1]
    folder = output / ("build-" + key)
    shutil.copytree(builds / folder.name / variant.lower(), folder,
                    ignore=shutil.ignore_patterns("bin", "obj", "*.log"))
    program = folder / "scorer/Program.cs"
    source = read_json(HERE / "retirement-allocations.json")["conditions"]["hosts"][key]
    reference = f"references/{variant}.cs"
    if sha(program) != PROGRAM[key] or sha(folder / reference) != source[reference]:
        raise ValueError("Changed program or reference")
    substitute(program, ("builds = 5, cycles = 12", "builds = 1, cycles = 0"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + variant, cwd=folder)
    binary = folder / "bin/Release/net10.0/LoadSearch.dll"
    for arm in arms:
        target = output / arm
        target.mkdir()
        for name, digest in manifests[arm].items():
            path = clients / arm / name
            if sha(path) != digest:
                raise ValueError(f"Changed host input {path}")
            shutil.copy(binary if name == binary.name else path, target)
    return sha(binary)


def pair(session, client, shape, batch, statements):
    """Park all workers before timing, reversing their order on alternating pairs."""
    offset = (batch // 2) % 3
    order = ARMS[offset:] + ARMS[:offset]
    arms = order if batch % 2 == 0 else order[::-1]
    with ExitStack() as stack:
        workers = {}
        for arm in arms:
            name = f"{shape}{batch}{arm}"
            session.condition = name
            workers[arm] = stack.enter_context(worker(client, session, "27017", session.output / arm, name, True))
        windows = admit()
        results = {}
        for arm, process in workers.items():
            session.condition = f"{shape}{batch}{arm}"
            before = ticks()
            print("run", file=process.stdin, flush=True)
            sample, = json.loads(response(process, session.condition))
            sample["idle"] = idle(before, ticks())
            if sample["mode"] != "rebuild" or sample["roots"] != 100000 or process.wait(timeout=30):
                raise ValueError("Incomplete first publication")
            summarize(sample, statements)
            results[arm] = sample
            print(session.condition, round(sample["ms"]), sample["idle"], flush=True)
        return dict(shape=shape, batch=batch, order=arms, windows=windows, results=results)


def measure(output, builds, clients):
    """Keep all pairs, including those without CPU headroom, on the full run's images."""
    prior = read_json(HERE / "sorted-refresh.json")
    baseline = prior["conditions"]
    if not prior["passed"]:
        raise ValueError("Missing full comparison")
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    statements[16] = baseline["writes"][0]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "firstpub", pilot.VerdictError, server_args=options) as session:
        session.condition = "prepare"
        binary = {
            "conventional": prepare(output, builds, clients, baseline["hosts"], "Conventional", ARMS[:1]),
            "sdk": prepare(output, builds, clients, baseline["hosts"], "Cohesive", ARMS[1:]),
        }
        runs = []
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            for batch in range(6):
                for shape in ("flat", "skew"):
                    runs.append(pair(session, client, shape, batch, statements))
                    # Each verified worker exits after its first build. Reclaim the disposable stores.
                    for arm in ARMS:
                        capture("docker", "exec", session.container, "dropdb", "-U", "postgres", f"{shape}{batch}{arm}")
        paths = ("first_publication.py", "sorted-refresh.json", "retirement-allocations.json",
                 "current-overlap.json", "client_costs.py", "linux_spin.py", "skew_tail.py", "retirement.py")
        session.report(dict(parent=baseline["parent"], revision=baseline["revision"], executable=binary,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve())
