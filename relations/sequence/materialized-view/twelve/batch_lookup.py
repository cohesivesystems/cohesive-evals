"""Test the multi-owner reverse lookup cost against the two original batch-size hosts."""
import argparse
from contextlib import ExitStack
import json
from pathlib import Path
import shutil

from batch_sizes import ARMS
from indexed_sources import adapter_project
from linux_spin import containers, worker
from retirement import HERE, capture, pilot, read_json, response, run, sha, substitute, verification_run

LENGTH = 3840  # A multiple of every size, including 24, 40 and 48.
SIZES = (16, 24, 32, 40, 48, 64)
ORDER = (*ARMS, "direct")
ADAPTER = "Cohesive.Adapters.Postgres.dll"


def archive(output, sdk):
    """Extract the SDK commit used for the original transaction-size comparison."""
    revision = read_json(HERE / "sdk-batches.json")["conditions"]["revision"]
    project = adapter_project(output, sdk, revision)
    targets = output / "targets.tar"
    run("git", "archive", "-o", targets, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", targets, "-C", output / revision)
    return output / revision, project


def copy_hosts(output, sizes):
    """Require byte-identical runtime files from the first completed comparison."""
    for arm, files in read_json(HERE / "batch-sizes.json")["conditions"]["hosts"].items():
        target = output / arm
        target.mkdir()
        for name, digest in files.items():
            path = sizes / arm / name
            if sha(path) != digest:
                raise ValueError(f"Changed runtime {path}")
            shutil.copy(path, target)


def trial(output, sdk):
    """Bypass reverse paging only for complete, single-page direct inverse owner hits."""
    _, project = archive(output, sdk)
    # Fall back to normal paging for partial hits. Never pass missing inverse owners to deletion.
    substitute(project.parent / "PostgresRootedView.cs",
               ("if (direct is { DirectOwner: true } && keys.Length == 1)", """if (direct is { DirectOwner: true } && keys.Length > 1 && keys.Length <= pageSize)
        {
            List<string> requested = [.. keys];
            var matched = await ReadOwners(requested, ct);
            if (matched.Count == keys.Length)
            {
                await ReplacePage(generation, requested, matched, mode, ct);
                return matched.Count;
            }
        }
        if (direct is { DirectOwner: true } && keys.Length == 1)"""))
    run("dotnet", "build", project, "-c", "Release", "-p:NuGetAudit=false")
    shutil.copytree(output / "compiled", output / "direct")
    shutil.copy(project.parent / "bin/Release/net10.0" / ADAPTER, output / "direct")


def schedule(session, client, shape, reverse):
    """Mirror arm order and rotate positions while retaining paired out-and-back streams."""
    streams = []
    with ExitStack() as stack:
        processes = {}
        for arm in (ORDER[::-1] if reverse else ORDER):
            name = shape + str(int(reverse)) + arm
            session.condition = name
            process = stack.enter_context(worker(client, session, "27017", session.output / arm, name, True))
            print("run", file=process.stdin, flush=True)
            if response(process, name) != "on/on":
                raise pilot.VerdictError(name, "Missing rollback verification")
            processes[arm] = process
        for size in (SIZES[::-1] if reverse else SIZES):
            for per_root in (1, 2):
                for direction in ("out", "back"):
                    offset = (SIZES.index(size) + per_root + int(direction == "back")) % 3
                    order = ORDER[offset:] + ORDER[:offset]
                    samples = {}
                    for arm in (order[::-1] if reverse else order):
                        session.condition = f"{shape}-{reverse}-{size}-{per_root}-{direction}-{arm}"
                        process = processes[arm]
                        print(size, per_root, 0, LENGTH, file=process.stdin, flush=True)
                        result = json.loads(response(process, session.condition))
                        if len(result["finishes"]) * size != LENGTH:
                            raise pilot.VerdictError(session.condition, "Incomplete stream")
                        samples[arm] = result
                    streams.append(dict(size=size, perRoot=per_root, direction=direction, samples=samples))
            print(shape, reverse, size, flush=True)
        for process in processes.values():
            print("stop", file=process.stdin, flush=True)
            if process.wait(timeout=30):
                raise RuntimeError("Worker failed after verification")
    return dict(shape=shape, reverse=reverse, streams=streams)


def measure(output, sizes, sdk):
    """Time the isolated adapter change without profilers or thread-pool overrides."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "batchlookup", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        copy_hosts(output, sizes)
        trial(output, sdk)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            runs = [schedule(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("batch_lookup.py", "batch-sizes.json", "sdk-batches.json", "optimized-pages.json",
                 "indexed_sources.py", "linux_spin.py")
        session.report(dict(adapter=sha(output / "direct" / ADAPTER), length=LENGTH,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "sizes", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sizes.resolve(), args.sdk.resolve())
