"""Repeat the matched batch-size matrix with validated key readers and direct owner pages."""
import argparse
import json
from pathlib import Path
import shutil

from batch_lookup import ADAPTER, copy_hosts
from batch_sizes import ARMS, LENGTH, pair
from indexed_sources import adapter_project
from linux_spin import command, containers
from retirement import HERE, capture, pilot, read_json, run, sha, verification_run

SDK = "109ba50181e350c9135420083d9e0d758213bf58"
UPDATED = ("Cohesive.Relations.dll", ADAPTER)


def prepare(output, sizes, clients, sdk, baseline):
    """Keep the verified application hosts and swap the same two libraries into the scorer."""
    copy_hosts(output, sizes)
    checks = output / "checks"
    checks.mkdir()
    for name, digest in baseline["hosts"]["compiledchecks"].items():
        source = clients / "compiledchecks" / name
        if sha(source) != digest:
            raise ValueError(f"Changed qualification dependency {name}")
        shutil.copy(source, checks)
    project = adapter_project(output, sdk, SDK)
    targets = output / "targets.tar"
    run("git", "archive", "-o", targets, SDK, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", targets, "-C", output / SDK)
    run("dotnet", "build", project, "-c", "Release", "-p:NuGetAudit=false")
    for name in UPDATED:
        source = project.parent / "bin/Release/net10.0" / name
        shutil.copy(source, output / "compiled")
        shutil.copy(source, checks)
    return {arm: {p.name: sha(p) for p in sorted((output / arm).iterdir())} for arm in (*ARMS, "checks")}


def measure(output, sizes, clients, sdk):
    """Require original qualification verdicts and image identities before running the fixed schedule."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "fastbatches", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = prepare(output, sizes, clients, sdk, baseline)
        cases = {}
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed fixture images")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread-pool override")
            for mode in ("reference", "drop-type", "drop-move"):
                key = "compiled_" + mode.replace("-", "_")
                session.condition = key
                result = json.loads(capture(*command(client, session, "checks", key), mode))
                if result != baseline["cases"][key]:
                    raise pilot.VerdictError(key, str(result))
                cases[key] = result
            print("Qualification passed", flush=True)
            runs = [pair(session, client, shape, reverse)
                    for shape in ("flat", "skew") for reverse in (False, True)]
        paths = ("fast_batches.py", "batch_lookup.py", "batch_sizes.py", "BatchSizes.cs", "batch-sizes.json",
                 "indexed_sources.py", "linux_spin.py", "optimized-pages.json")
        session.report(dict(revision=SDK, hosts=hosts, length=LENGTH, cases=cases,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "sizes", "clients", "sdk"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sizes.resolve(), args.clients.resolve(), args.sdk.resolve())
