"""Fail on generic fallback in a separate, untimed compiled service copy."""

import argparse
import shutil
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import ADAPTER, REGISTRY
from cohesive_evals.order_details.fixture import (
    CHUNK_COUNT,
    COUNTS,
    application,
    check,
    fixture,
    guard_limits,
)
from cohesive_evals.runtime import run


def verify(work, engine):
    """Exercise transaction and provider limits during startup and verify all HTTP fixtures."""
    output = work / "guard"
    output.mkdir()
    folder = output / "service"
    conditions = work / "conditions"
    name = read_json(work / "sdk.json")["experiment"]
    candidate = conditions / REGISTRY[name].study.labels[-1]
    shutil.copytree(candidate, folder, ignore=shutil.ignore_patterns("bin", "obj"))
    run("git", "apply", work / "guard.patch", cwd=folder)
    shutil.copy2(work / "ReadGuard.cs", folder / "src/Fulfillment.Application")
    run(
        "dotnet",
        "build",
        "src/Fulfillment.Application/Fulfillment.Application.csproj",
        "-c",
        "Release",
        "-p:NuGetAudit=false",
        "-m:1",
        "-nr:false",
        "-p:UseSharedCompilation=false",
        cwd=folder,
    )
    counts = dict(COUNTS)
    if REGISTRY[name].build.guard.chunks:
        counts["chunks"] = CHUNK_COUNT
    seed, expected = fixture(counts)
    seed_path = output / "seed.json"
    dump(seed_path, seed)
    host = output / "host"
    library = Path("src/Fulfillment.Application/bin/Release/net10.0") / ADAPTER
    digest = sha(folder / library)
    if digest != sha(candidate / library):
        raise ValueError("Guarded application uses a different PostgreSQL adapter")
    with application(folder, host, seed_path, engine, False) as (conn, _, version):
        check(conn, expected, {})
    if (
        "Checked compiled transaction, rows and bytes"
        not in (host / "host.log").read_text()
    ):
        raise ValueError("Transactional and provider checks did not execute")
    dump(
        output / "checked.json",
        {
            "engine": engine,
            "database": version,
            "adapterSha256": digest,
            "noFallback": list(expected),
            **guard_limits(),
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    verify(Path(__file__).resolve().parent, parser.parse_args().engine)
