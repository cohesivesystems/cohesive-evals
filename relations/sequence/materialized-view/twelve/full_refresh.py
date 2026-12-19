"""Replay committed builds and individual changes with the verified batch SDK and original hosts."""
import argparse
from pathlib import Path
import shutil

from fast_batches import SDK, UPDATED
from retirement import (ARMS, HERE, SPIN, capture, containers, pilot, qualify, read_json,
                        schedule, sha, verification_run)


def install(output, builds, fast, baseline):
    """Verify both archived inputs and replace only the two changed SDK libraries on one arm."""
    candidate = read_json(HERE / "fast-batches.json")
    if not candidate["passed"] or candidate["conditions"]["revision"] != SDK:
        raise ValueError("Unexpected batch SDK")
    hosts = {}
    for arm in ARMS:
        for suffix in ("", "checks"):
            source = ("conventional" if arm == "conventional" else "compiled") + suffix
            target = output / (arm + suffix)
            target.mkdir()
            manifest = {}
            for name, digest in baseline["hosts"][source].items():
                path = builds / source / name
                if arm == "compiled" and name in UPDATED:
                    path = fast / "compiled" / name
                    digest = candidate["conditions"]["hosts"]["compiled"][name]
                if sha(path) != digest:
                    raise ValueError(f"Changed binary {path}")
                shutil.copy(path, target)
                manifest[name] = digest
            settings = read_json(target / "LoadSearch.runtimeconfig.json")["runtimeOptions"]
            if SPIN in settings["configProperties"]:
                raise ValueError("Unexpected spin override")
            hosts[target.name] = manifest
    return hosts


def measure(output, builds, fast, reverse):
    """Requalify all three arms and repeat the original mirrored Linux schedule."""
    prior = read_json(HERE / "optimized-pages.json")
    baseline = prior["conditions"]
    statements = read_json(HERE / "current-overlap.json")["conditions"]["statements"]
    statements.append(baseline["freshInsert"])
    # The parent and candidate use the same physical source-document table.
    aliases = [q.replace("cohesive_root_documents", "cohesive_root_source_documents") for q in statements]
    options = ("-c", "shared_preload_libraries=pg_stat_statements")
    with verification_run(output, "fullrefresh", pilot.VerdictError, server_args=options) as session:
        session.condition = "install"
        hosts = install(output, builds, fast, baseline)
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
        paths = ("full_refresh.py", "retirement.py", "linux_spin.py", "compiled_pages.py",
                 "fast_batches.py", "optimized-pages.json", "fast-batches.json", "current-overlap.json")
        session.report(dict(parent=baseline["revision"], revision=SDK, reverse=reverse, cases=cases,
                            linuxImageId=baseline["linuxImageId"], mongoImageId=image, hosts=hosts,
                            inputs={p: sha(HERE / p) for p in paths}, runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "builds", "fast"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.builds.resolve(), args.fast.resolve(), args.reverse)
