"""Measure rereading two parent text fields in the conventional prepared reader."""

import argparse
import shutil
from contextlib import ExitStack
from pathlib import Path

from cohesive_evals.evidence import dump
from cohesive_evals.order_details.sampling import batch, opened
from cohesive_evals.runtime import run


def compare(root, out, engine):
    """Vary only the conventional reader loop, keeping SQL, data and output fixed."""
    control = root / "conditions/conventional"
    folder = root / "conditions/recheck"
    shutil.copytree(control, folder, ignore=shutil.ignore_patterns("bin", "obj"))
    run("git", "apply", root / "recheck.patch", cwd=folder)
    run("dotnet", "restore", "--locked-mode", "-p:NuGetAudit=false", cwd=folder)
    run(
        "dotnet",
        "build",
        "--no-restore",
        "-c",
        "Release",
        "-m:1",
        "-nr:false",
        "-p:UseSharedCompilation=false",
        cwd=folder,
    )
    labels = ("conventional", "recheck")
    directory = out / "parent"
    directory.mkdir()
    reference = {}
    samples = []
    with ExitStack() as stack:
        hosts = {
            label: opened(stack, root, directory, label, engine, True, reference)
            for label in labels
        }
        for label in labels:
            batch(hosts[label][0], "wide", reference, 100)
        for i in range(16):
            for label in labels if i % 2 else labels[::-1]:
                samples.append(
                    {"label": label, **batch(hosts[label][0], "wide", reference, 500)}
                )
        dump(
            out / "parent.json",
            {
                "engine": engine,
                "hosts": {k: v[1] for k, v in hosts.items()},
                "samples": samples,
            },
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    args = parser.parse_args()
    compare(Path.cwd(), args.output.resolve(), args.engine)
