"""Cross-check EventPipe with six seconds of on-CPU samples per warmed macOS client."""
import argparse
import json
from pathlib import Path
import subprocess
import time

from child_latency import response, worker
from client_stacks import HERE, capture, pilot, prepare, read_json, sha, stage, verification_run


def sample(process, target):
    """Release the rebuild barrier after Instruments starts, rejecting short operations."""
    key = f"local.loadsearch.started.{process.pid}"
    with subprocess.Popen(["notifyutil", "-1", key]) as wait:
        try:
            with subprocess.Popen(["xcrun", "xctrace", "record", "--template", "Time Profiler",
                                   "--attach", str(process.pid), "--time-limit", "6s", "--output", str(target),
                                   "--notify-tracing-started", key]) as trace:
                try:
                    if wait.wait(timeout=25):
                        raise RuntimeError("Missing recording notification")
                    start = time.monotonic()
                    print("run", file=process.stdin, flush=True)
                    result, = json.loads(response(process, target.name))
                    if trace.wait(timeout=45) or result["ms"] < 6500:
                        raise RuntimeError("Incomplete native sample window")
                    print(target.name, time.monotonic() - start, result, flush=True)
                    return result
                finally:
                    if trace.poll() is None:
                        trace.kill()
        finally:
            if wait.poll() is None:
                wait.kill()


def profile(output, sdk):
    """Repeat the managed qualification and profile only the two replacement builds."""
    previous = read_json(HERE / "client-stacks.json")
    if not previous["passed"]:
        raise ValueError("Missing managed qualification")
    source = previous["conditions"]
    for path, digest in source["inputs"].items():
        if sha(HERE / path) != digest:
            raise ValueError(f"Changed input {path}")
    revision = source["revision"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "nativestacks", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        baseline = read_json(HERE / "current-overlap.json")["conditions"]
        cases = prepare(session, port, output, sdk, {"candidate": revision}, baseline, "both", True)
        session.condition = "build"
        folder = output / "candidate"
        stage(folder)
        runs = []
        config = folder / "bin/Release/net10.0/LoadSearch.runtimeconfig.json"
        # Reverse the arm order on skew. Each worker owns fresh SQL and Mongo databases.
        for shape, zero in (("flat", False), ("flat", True), ("skew", True), ("skew", False)):
            name = shape + ("zero" if zero else "default")
            session.condition = name
            settings = read_json(config)
            switches = settings["runtimeOptions"]["configProperties"]
            key = "System.Threading.ThreadPool.UnfairSemaphoreSpinLimit"
            if zero:
                switches[key] = 0
            else:
                switches.pop(key, None)
            config.write_text(json.dumps(settings))
            with worker(session, port, folder, name, True) as process:
                print("run", file=process.stdin, flush=True)
                warmup, = json.loads(response(process, name))
                samples = [sample(process, output / f"{name}{step}.trace") for step in (1, 2)]
                if process.wait(timeout=30):
                    raise ValueError("Scorer exited unsuccessfully")
                runs.append(dict(shape=shape, spinLimit=switches.get(key), samples=[warmup, *samples]))
        paths = ("native_stacks.py", "client-stacks.json")
        session.report(dict(revision=revision, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            xctrace=capture("xcrun", "xctrace", "version"),
                            inputs={p: sha(HERE / p) for p in paths}, cases=cases, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    profile(args.output.resolve(), args.sdk.resolve())
