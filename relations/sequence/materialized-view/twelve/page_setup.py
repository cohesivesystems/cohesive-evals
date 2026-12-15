"""Compare successive page setup and collection optimizations against the previous SDK and C#."""
import argparse
from pathlib import Path
import shutil

from retirement import (ARMS, HERE, REVISION as PARENT, SPIN, adapter_project, capture, containers, pilot,
                        qualify, read_json, run, schedule, sha, verification_run)

REVISION = "025d90ee38bc36dec33cdf015d2188b6efc52867"
COLLECTIONS = "b4aba26c7f911924c310561df607cc8e5bfe1f23"
INPUTS = ("page_setup.py", "retirement.py", "linux_spin.py", "compiled_pages.py",
          "current-overlap.json")


def install(output, builds, sdk, baseline, revision):
    """Copy the verified hosts and swap only the Relations assembly on the candidate."""
    prior = read_json(builds / "report.json")
    if not prior["passed"] or prior["conditions"]["revision"] != baseline["revision"]:
        raise ValueError("Expected successful prior comparison")
    changed = capture("git", "diff", "--name-only", baseline["revision"], revision, cwd=sdk)
    if any(not p.startswith(("src/Cohesive.Relations/", "src/Cohesive.Relations.Tests/"))
           for p in changed.splitlines()):
        raise ValueError("Unexpected SDK change outside Relations")
    adapter_project(output, sdk, revision)
    root = output / revision
    archive = root / "targets.tar"
    run("git", "archive", "-o", archive, revision, "eng/PackageReadme.targets", cwd=sdk)
    run("tar", "-xf", archive, "-C", root)
    project = root / "src/Cohesive.Relations"
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", cwd=project)
    library = "Cohesive.Relations.dll"
    hosts = {}
    for arm in ARMS:
        for suffix in ("", "checks"):
            source = ("conventional" if arm == "conventional" else "compiled") + suffix
            host = output / (arm + suffix)
            host.mkdir()
            for name, digest in baseline["hosts"][source].items():
                path = builds / source / name
                if sha(path) != digest:
                    raise ValueError(f"Unexpected original binary {path}")
                if arm == "compiled" and name == library:
                    path = project / "bin/Release/net10.0" / library
                shutil.copy(path, host)
            if SPIN in read_json(host / "LoadSearch.runtimeconfig.json")["runtimeOptions"]["configProperties"]:
                raise ValueError("Unexpected spin override")
            hosts[host.name] = {p.name: sha(p) for p in sorted(host.iterdir())}
    return hosts


def measure(output, builds, sdk, reverse, collections=False):
    """Require the original Linux verdicts and replay both 100K distributions in the requested order."""
    source = "page-setup.json" if collections else "retirement.json"
    parent, revision = (REVISION, COLLECTIONS) if collections else (PARENT, REVISION)
    prior = read_json(HERE / source)
    if not prior["passed"] or prior["conditions"]["revision"] != parent:
        raise ValueError("Unexpected baseline revision")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    # The retirement schedule normalizes the candidate's table. Its new baseline
    # now writes that same table, so map its physical statement to the same ID.
    aliases = [q.replace("cohesive_root_documents", "cohesive_root_source_documents") for q in statements]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "pagesetup", pilot.VerdictError, server_args=options) as session:
        session.condition = "build"
        hosts = install(output, builds, sdk, baseline, revision)
        with containers(session, baseline["linuxImageId"]) as (client, image):
            if image != baseline["mongoImageId"] or session.image_id != prior["postgresImageId"]:
                raise ValueError("Changed database image")
            if "threadpool" in capture("docker", "exec", client, "env").lower():
                raise ValueError("Unexpected thread pool configuration")
            cases = qualify(session, client, baseline)
            runs = schedule(client, session, statements + aliases, reverse)
            for step in runs:
                for sample in step["samples"]:
                    for cost in sample["costs"]:
                        if cost["statement"] >= len(statements):
                            cost["statement"] -= len(statements)
        session.report(dict(parent=parent, revision=revision, reverse=reverse, cases=cases,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, hosts=hosts,
                            inputs={p: sha(HERE / p) for p in (*INPUTS, source)}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("builds", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--collections", action="store_true", help="Use the page setup builds as the baseline")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.sdk.resolve(), args.reverse, args.collections)
