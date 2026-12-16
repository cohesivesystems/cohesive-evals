"""Compare the published scheduling and document transport changes on the full refresh workload."""
import argparse
from pathlib import Path
import shutil

from fast_batches import SDK as PARENT, UPDATED, adapter_project
from retirement import (ARMS, HERE, SPIN, capture, containers, pilot, qualify, read_json, run,
                        schedule, sha, verification_run)

SDK = "fc4c3e4ad167df96dc32accada4843c3af6a2ff1"
SELECT = "select $1, root, body::jsonb from unnest($2::text[], $3::text[]) d(root, body)"


def install(output, builds, sdk, baseline):
    """Build a clean SDK archive and verify every application and control binary before use."""
    project = adapter_project(output, sdk, SDK)
    targets = output / "targets.tar"
    run("git", "archive", "-o", targets, SDK, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", targets, "-C", output / SDK)
    run("dotnet", "build", project, "-c", "Release", "-p:NuGetAudit=false")
    hosts = {}
    for arm in ARMS:
        for suffix in ("", "checks"):
            source = ("conventional" if arm == "conventional" else "compiled") + suffix
            target = output / (arm + suffix)
            target.mkdir()
            manifest = {}
            for name, digest in baseline["hosts"][source].items():
                path = builds / source / name
                if sha(path) != digest:
                    raise ValueError(f"Changed host input {path}")
                if arm == "compiled" and name in UPDATED:
                    path = project.parent / "bin/Release/net10.0" / name
                shutil.copy(path, target)
                manifest[name] = sha(target / name)
            settings = read_json(target / "LoadSearch.runtimeconfig.json")["runtimeOptions"]
            if SPIN in settings["configProperties"]:
                raise ValueError("Unexpected spin override")
            hosts[target.name] = manifest
    return hosts


def measure(output, builds, sdk, reverse):
    """Qualify and rotate all three hosts, keeping distinct statement IDs for new writes."""
    prior = read_json(HERE / "full-refresh.json")
    baseline = prior["conditions"]
    if not prior["passed"] or baseline["revision"] != PARENT:
        raise ValueError("Unexpected parent")
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    statements.append(read_json(HERE / "optimized-pages.json")["conditions"]["freshInsert"])
    writes = [query.replace(query.splitlines()[1], SELECT) for query in (statements[16], statements[-1])]
    statements.extend(writes)
    aliases = [q.replace("cohesive_root_documents", "cohesive_root_source_documents") for q in statements]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "storerefresh", pilot.VerdictError, server_args=options) as session:
        session.condition = "install"
        hosts = install(output, builds, sdk, baseline)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool override")
            cases = qualify(session, client, baseline)
            runs = schedule(client, session, statements + aliases, reverse)
            for step in runs:
                for sample in step["samples"]:
                    for cost in sample["costs"]:
                        cost["statement"] %= len(statements)
        paths = ("store_refresh.py", "retirement.py", "linux_spin.py", "compiled_pages.py",
                 "fast_batches.py", "indexed_sources.py", "optimized-pages.json", "full-refresh.json",
                 "current-overlap.json")
        session.report(dict(parent=PARENT, revision=SDK, reverse=reverse, cases=cases, writes=writes,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, hosts=hosts,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "sdk"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve(), args.reverse)
