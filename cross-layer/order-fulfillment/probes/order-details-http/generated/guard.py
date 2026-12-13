"""Fail on generic fallback in a separate, untimed compiled service copy."""

import argparse
import shutil
from pathlib import Path

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run

from probe import application, fixture
from runprobe import COUNTS, check


def verify(work, engine):
    """Exercise transaction and provider limits during startup and verify all HTTP fixtures."""
    output = work / "guard"
    output.mkdir()
    folder = output / "service"
    shutil.copytree(
        work / "conditions/direct", folder, ignore=shutil.ignore_patterns("bin", "obj")
    )
    run("git", "apply", work / "guard.patch", cwd=folder)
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
    counts = (
        {**COUNTS, "chunks": 1025}
        if (work / "conditions/flat").exists() or (work / "conditions/decode").exists()
        else COUNTS
    )
    seed, expected = fixture(counts)
    seed_path = output / "seed.json"
    dump(seed_path, seed)
    host = output / "host"
    library = (
        "src/Fulfillment.Application/bin/Release/net10.0/Cohesive.Adapters.Postgres.dll"
    )
    digest = sha(folder / library)
    if digest != sha(work / "conditions/direct" / library):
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
            "transaction": {"rows": 8, "bytes": 344},
            "rejectedLimits": {"rows": 7, "bytes": 343},
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    verify(Path(__file__).resolve().parent, parser.parse_args().engine)
