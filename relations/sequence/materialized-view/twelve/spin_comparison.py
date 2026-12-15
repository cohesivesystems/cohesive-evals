"""Compare both concurrent 100K references with default and zero worker spin, without tracing."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import shutil

from child_latency import response, worker
from current_pair import BASE, HERE, enable_typed_pages, pilot, prepare, stage
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

ARMS = ("conventional", "cohesive", "conventionalzero", "cohesivezero")
SPIN = "System.Threading.ThreadPool.UnfairSemaphoreSpinLimit"


def build_hosts(output, arm):
    """Add process counters to the verifier and clone the binary before setting zero spin."""
    folder = output / arm
    substitute(folder / "scorer/Program.cs",
               ("builds = 5, cycles = 12", "builds = 5, cycles = 0"),
               ("async Task Measure(", "using var client = Process.GetCurrentProcess();\nasync Task Measure("),
               ("var timer = Stopwatch.StartNew();", """client.Refresh();
    var user = client.UserProcessorTime;
    var kernel = client.PrivilegedProcessorTime;
    var timer = Stopwatch.StartNew();"""),
               ("timer.Stop();", """timer.Stop();
    client.Refresh();
    var userMs = (client.UserProcessorTime - user).TotalMilliseconds;
    var kernelMs = (client.PrivilegedProcessorTime - kernel).TotalMilliseconds;"""),
               ("allocated, costs });", "allocated, userMs, kernelMs, costs });"))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=" + arm.capitalize(), cwd=folder)
    if arm == "cohesive":
        enable_typed_pages(folder, True)
    other = output / (arm + "zero")
    shutil.copytree(folder / "bin", other / "bin")
    path = other / "bin/Release/net10.0/LoadSearch.runtimeconfig.json"
    config = read_json(path)
    switches = config["runtimeOptions"]["configProperties"]
    if SPIN in switches:
        raise ValueError("Baseline already sets a spin limit")
    switches[SPIN] = 0
    path.write_text(json.dumps(config))


def qualify(session, port, output, sdk, revision, baseline):
    """Recheck the typed SDK and the frozen conventional binding with overlapped Mongo reads."""
    cases = prepare(session, port, output, sdk, {"cohesive": revision}, baseline, "both", True)
    session.condition = "build"
    checks = stage(output, None, "Conventional", False, True)
    workload = stage(output, None, "Conventional", True, True)
    for folder in (checks, workload):
        if sha(folder / "references/Conventional.cs") != baseline["conventional"]:
            raise ValueError("Changed conventional reference")
    for mode in ("reference", "drop-type", "drop-move"):
        database = "conventional_" + mode.replace("-", "_")
        session.condition = database
        capture("docker", "exec", session.container, "createdb", "-U", "postgres", database)
        log = checks / (mode + ".log")
        pilot.run_scorer(session, port, checks, database, log, mode)
        cases[database] = read_json(log)
        if cases[database] != baseline["cases"][database]:
            raise pilot.VerdictError(database, str(cases[database]))
        print(database, cases[database], flush=True)
    session.condition = "build"
    for arm in ARMS[:2]:
        build_hosts(output, arm)
    return cases


def replacements(session, port, output, statements, launch=worker, reverse=False):
    """Use one active worker, balancing all positions and ordered neighbors within four rounds."""
    runs = []
    for shape in ("flat", "skew"):
        arms = ARMS if shape == "flat" else ARMS[::-1]
        with ExitStack() as stack:
            processes = {}
            for arm in reversed(arms) if reverse else arms:
                session.condition = shape + arm
                processes[arm] = stack.enter_context(launch(session, port, output / arm, shape + arm, True))
            for step in range(5):
                order = arms if not step else [arms[(step - 1 + i) % 4] for i in (0, 1, 3, 2)]
                for arm in reversed(order) if reverse else order:
                    session.condition = f"{shape}-{step}-{arm}"
                    process = processes[arm]
                    print("run", file=process.stdin, flush=True)
                    sample, = json.loads(response(process, session.condition))
                    if sample["mode"] != "rebuild" or sample["roots"] != 100000:
                        raise ValueError("Unexpected operation")
                    for cost in sample["costs"]:
                        cost["statement"] = statements.index(cost.pop("query"))
                    runs.append(dict(shape=shape, arm=arm, step=step, **sample))
                    print(session.condition, round(sample["ms"]), round(sample["userMs"] + sample["kernelMs"]), flush=True)
            for process in processes.values():
                if process.wait(timeout=30):
                    raise ValueError("Scorer exited unsuccessfully")
    return runs


def measure(output, sdk):
    """Reject changed fixtures or runtime overrides and retain the entire verified schedule."""
    for key in os.environ:
        if key.lower().startswith(("dotnet_", "complus_")) and (
                "eventpipe" in key.lower() or "unfairsemaphorespinlimit" in key.lower()):
            raise ValueError(f"Unset {key} before comparing")
    original = read_json(HERE / "current-overlap.json")
    pair = read_json(HERE / "page-positions.json")
    qualified = read_json(HERE / "qualified.json")
    if not all(r["passed"] for r in (original, pair, qualified)):
        raise ValueError("Missing qualification")
    baseline = original["conditions"]
    revision = pair["conditions"]["revisions"]["candidate"]
    for base, inputs in ((BASE, qualified["conditions"]["inputs"]), (HERE, baseline["inputs"]),
                         (HERE, pair["conditions"]["inputs"])):
        for path, digest in inputs.items():
            if sha(base / path) != digest:
                raise ValueError(f"Changed input {path}")
    pilot.verify_packages()
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "spincompare", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        cases = qualify(session, port, output, sdk, revision, baseline)
        runs = replacements(session, port, output, baseline["statements"])
        paths = ("spin_comparison.py", "page-positions.json", "current-overlap.json")
        session.report(dict(revision=revision, spinKey=SPIN, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
