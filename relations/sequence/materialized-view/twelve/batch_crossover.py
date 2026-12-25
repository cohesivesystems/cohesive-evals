"""Alternate direct and paged owner reads inside the same Linux process and PostgreSQL store."""
import argparse
import json
from pathlib import Path
import shutil

from batch_lookup import ADAPTER, LENGTH, trial
from batch_sizes import build
from linux_spin import command, containers
from retirement import HERE, capture, pilot, read_json, run, sha, substitute, verification_run


def prepare(output, builds, clients, sdk_run, sdk, baseline):
    """Gate the disposable shortcut with a per-transaction switch shared by both treatments."""
    build(output, builds, clients, sdk_run, baseline)
    trial(output, sdk)
    revision = read_json(HERE / "sdk-batches.json")["conditions"]["revision"]
    root = output / revision
    folder = output / "build-compiled"
    substitute(folder / "LoadSearch.csproj", (str(sdk_run / revision), str(root)))
    substitute(root / "src/adapters/Cohesive.Adapters.Postgres/PostgresRootedView.cs",
               ("keys.Length > 1 && keys.Length <= pageSize",
                'keys.Length > 1 && keys.Length <= pageSize && AppContext.TryGetSwitch("Trial.Direct", out var enabled) && enabled'))
    substitute(folder / "scorer/Program.cs",
               ("starts[j] = timer.Elapsed.TotalMilliseconds;", """// ABBA balances positions. Flip the assignment on the next pair of streams.
        bool direct = (j % 4 is 1 or 2) != (fields[4] == "flip");
        AppContext.SetSwitch("Trial.Direct", direct);
        starts[j] = timer.Elapsed.TotalMilliseconds;"""))
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", "-p:Variant=Cohesive", cwd=folder)
    target = output / "direct"
    for name in ("LoadSearch.dll", ADAPTER):
        shutil.copy(folder / "bin/Release/net10.0" / name, target)
    return {p.name: sha(p) for p in sorted(target.iterdir())}


def collect(session, client, shape):
    """Warm both paths, repeat all owner positions under both policies and keep paired durations."""
    session.condition = shape
    blocks = [(32, 1), (32, 2), (64, 1)]
    order = blocks if shape == "flat" else blocks[::-1]
    schedule = [(size, per, flip) for size, per in order for flip in (False, True, True, False) for _ in range(2)]
    requests = ["run", "32 1 0 3840 normal", "32 1 0 3840 normal"]
    for size, per, flip in schedule:
        requests.append(f"{size} {per} 0 {LENGTH} " + ("flip" if flip else "normal"))
    lines = capture(*command(client, session, "direct", shape), input="\n".join([*requests, "stop", ""]),
                    timeout=480).splitlines()
    if lines[:2] != ["ready", "on/on"] or len(lines) != len(schedule) + 4:
        raise pilot.VerdictError(shape, "Missing verified comparisons")
    streams = []
    for (size, per, flip), line in zip(schedule, lines[4:], strict=True):
        data = json.loads(line)
        durations = [end - start for start, end in zip(data["starts"], data["finishes"], strict=True)]
        if len(durations) != LENGTH // size or min(durations) <= 0:
            raise pilot.VerdictError(shape, "Invalid crossover timings")
        streams.append(dict(size=size, perRoot=per, flip=flip, ms=durations))
    print(shape, flush=True)
    return dict(shape=shape, streams=streams)


def measure(output, builds, clients, sdk_run, sdk):
    """Run both shapes with the same images, transaction limits and thread-pool defaults."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "crossover", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        host = prepare(output, builds, clients, sdk_run, sdk, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [collect(session, client, shape) for shape in ("flat", "skew")]
        paths = ("batch_crossover.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "sdk-batches.json",
                 "optimized-pages.json", "retirement-allocations.json", "retirement.json",
                 "indexed_sources.py", "client_costs.py", "linux_spin.py")
        session.report(dict(host=host, length=LENGTH, inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "clients", "sdk_run", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.clients.resolve(), args.sdk_run.resolve(), args.sdk.resolve())
