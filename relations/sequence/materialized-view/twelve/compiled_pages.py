"""Compare compiled and interpreted snapshot readers with conventional C# on skewed Linux data."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from indexed_sources import adapter_project
from linux_phases import cohesive, stage
from linux_spin import command, containers, worker
from spin_comparison import HERE, SPIN, capture, pilot, read_json, response, run, sha, verification_run

REVISION = "5a63c720f5207b26485b68ec32b0f98237f7819a"
CLIENTS = ("conventional", "cohesive", "compiled")
ASSEMBLIES = ("Cohesive.dll", "Cohesive.Relations.dll", "Cohesive.Adapters.Postgres.dll")


def install(output, sdk, baseline):
    """Swap only the three SDK assemblies in copies of the original Release hosts."""
    root = output / "build" / REVISION
    adapter = adapter_project(root.parent, sdk, REVISION)
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, REVISION, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    changed = capture("git", "diff", "--name-only", baseline["revision"], REVISION, cwd=sdk)
    if any(not p.startswith(("src/Cohesive/", "src/Cohesive.Relations/", "src/Cohesive.Relations.Tests/"))
           for p in changed.splitlines()):
        raise ValueError("Unexpected SDK project change")
    for measured in (False, True):
        if measured:
            cohesive(root)
        run("dotnet", "build", adapter, "-c", "Release", "-p:NuGetAudit=false", cwd=root)
        for suffix in (("meter",) if measured else ("zero", "checks")):
            target = output / ("compiled" + suffix)
            shutil.copytree(output / ("cohesive" + suffix), target)
            for name in ASSEMBLIES:
                shutil.copy(adapter.parent / "bin/Release/net10.0" / name, target)
            switches = read_json(target / "LoadSearch.runtimeconfig.json")["runtimeOptions"]["configProperties"]
            if not switches["Cohesive.Experiment.TypedPages"]:
                raise ValueError("Missing typed reader")
            if suffix != "checks" and (switches[SPIN] != 0 or not switches["Cohesive.Experiment.RequireDirect"]):
                raise ValueError("Unexpected timing configuration")
    return {suffix: {p.name: sha(p) for p in sorted((output / ("compiled" + suffix)).iterdir())}
            for suffix in ("zero", "checks", "meter")}


def qualify(session, client, baseline):
    """Require the frozen success verdict and both named negative controls on Linux."""
    cases = {}
    for arm in CLIENTS:
        expected = "cohesive" if arm == "compiled" else arm
        for mode in ("reference", "drop-type", "drop-move"):
            key = "_" + mode.replace("-", "_")
            session.condition = arm + key
            result = json.loads(capture(*command(client, session, arm + "checks", session.condition), mode))
            if result != baseline["cases"][expected + key]:
                raise pilot.VerdictError(session.condition, str(result))
            cases[session.condition] = result
            print(session.condition, result, flush=True)
    return cases


def schedule(client, session, output, reverse, statements):
    """Interleave controls and diagnostics, reversing every position in the second batch."""
    arms = [name + suffix for suffix in ("zero", "meter") for name in CLIENTS]
    runs = []
    with ExitStack() as stack:
        workers = {}
        for name in reversed(arms) if reverse else arms:
            session.condition = name
            workers[name] = stack.enter_context(worker(client, session, "27017", output / name, "skew" + name, True))
        for step in range(5):
            order = arms if not step else [arms[(i + step - 1) % 6] for i in (0, 1, 5, 2, 4, 3)]
            for name in reversed(order) if reverse else order:
                session.condition = f"{step}-{name}"
                process = workers[name]
                print("run", file=process.stdin, flush=True)
                result, = json.loads(response(process, name))
                if result["mode"] != "rebuild" or result["roots"] != 100000:
                    raise ValueError("Unexpected operation")
                for cost in result["costs"]:
                    cost["statement"] = statements.index(cost.pop("query"))
                runs.append(dict(arm=name, step=step, **result))
                print(session.condition, round(result["ms"]), round(result["userMs"] + result["kernelMs"]),
                      result.get("phases", {}).get("projection"), flush=True)
        for process in workers.values():
            if process.wait(timeout=30):
                raise ValueError("Scorer exited unsuccessfully")
    return runs


def measure(output, builds, sdk, reverse):
    """Recreate the prior skew fixture and retain raw per-step results and binary hashes."""
    prior = read_json(HERE / "linux-spin.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "compiledpages", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        stage(output, builds, sdk, baseline)
        hosts = install(output, sdk, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            cases = qualify(session, client, baseline)
            runs = schedule(client, session, output, reverse, statements)
        paths = ("compiled_pages.py", "linux_phases.py", "LinuxPhases.cs", "linux_spin.py",
                 "linux-spin.json", "current-overlap.json")
        session.report(dict(parent=baseline["revision"], revision=REVISION, reverse=reverse, cases=cases,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, hosts=hosts,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve(), args.reverse)
