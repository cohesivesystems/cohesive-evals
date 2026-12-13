"""Use separate hosts for process-wide .NET allocation measurements."""

import argparse
import re
import shutil
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, sha
from cohesive_evals.order_details.fixture import (
    COUNTS,
    STREAMING,
    TIMED,
    application,
    check,
    fixture,
)
from cohesive_evals.runtime import run


def read_batches(log):
    """Require all five allocation batches per fixture, in order."""
    records = re.findall(
        r"^Allocation (\w+) (\d+) (\d+) (\d+)$", log.read_text(), re.MULTILINE
    )
    if [(key, int(index), int(n)) for key, index, n, _ in records] != [
        (key, i, 100) for key in TIMED for i in range(5)
    ]:
        raise ValueError(f"Missing allocation batches in {log}")
    return {
        key: [int(value) for name, _, _, value in records if name == key]
        for key in TIMED
    }


def read_stages(log):
    """Check the SQL reference and the five thread-local batches for each nested stage."""
    text = log.read_text()
    templates = re.findall(r"^Template (\d+) (True|False)$", text, re.MULTILINE)
    if len(templates) != 1:
        raise ValueError(f"Expected one template check in {log}")
    length, reused = templates[0]
    records = re.findall(r"^Stage (\w+) (\d+) (\d+) (\d+)$", text, re.MULTILINE)
    names = ("input", "bind", "command")
    if [(name, int(index), int(n)) for name, index, n, _ in records] != [
        (name, i, 1000) for name in names for i in range(5)
    ]:
        raise ValueError(f"Missing command measurements in {log}")
    return {
        "sqlCharacters": int(length),
        "sameTextObject": reused == "True",
        "callsPerBatch": 1000,
        "batchBytes": {
            name: [int(v) for k, _, _, v in records if k == name] for name in names
        },
    }


def measure(work, engine):
    """Rebuild patched copies, verify identical dependencies and compare responses."""
    output = work / "allocations"
    output.mkdir()
    data, expected = fixture(COUNTS)
    seed = output / "seed.json"
    dump(seed, data)
    reference = {}
    samples = {}
    stages = {}
    commands = (work / "variants.json").exists()
    json_writer = (work / "compare_json.py").exists()
    for label in ("cohesive", "direct") if json_writer else STREAMING:
        source = work / "conditions" / label
        folder = output / label
        shutil.copytree(source, folder, ignore=shutil.ignore_patterns("bin", "obj"))
        run("git", "apply", work / "allocations.patch", cwd=folder)
        if commands and label != "conventional":
            run("git", "apply", work / "stages.patch", cwd=folder)
        project = Path("src/Fulfillment.Application")
        run(
            "dotnet",
            "build",
            project / "Fulfillment.Application.csproj",
            "-c",
            "Release",
            "-m:1",
            "-nr:false",
            "-p:UseSharedCompilation=false",
            "-p:NuGetAudit=false",
            cwd=folder,
        )
        binaries = project / "bin/Release/net10.0"
        if json_writer and label == "cohesive":
            (folder / binaries / "dto-control").touch()
        if commands and label != "conventional":
            # Rebuilding the app links the latest adapter. Restore its exact timed variant.
            adapter = binaries / "Cohesive.Adapters.Postgres.dll"
            shutil.copy2(source / adapter, folder / adapter)
        for dll in (source / binaries).glob("*.dll"):
            if dll.name != "Fulfillment.Application.dll" and sha(dll) != sha(
                folder / binaries / dll.name
            ):
                raise ValueError(f"Changed dependency in {label}: {dll.name}")
        host = output / f"{label}-host"
        with application(folder, host, seed, engine, False) as (client, _, version):
            check(client, expected, reference)
        samples[label] = read_batches(host / "host.log")
        if commands and label != "conventional":
            stages[label] = read_stages(host / "host.log")
            stages[label]["adapterSha256"] = sha(folder / adapter)
    if commands:
        dump(output / "stages.json", stages)
    dump(
        output / "checked.json",
        {
            "engine": engine,
            "database": version,
            "seedSha256": sha(seed),
            "callsPerBatch": 100,
            "batchBytes": samples,
            "medianBytesPerRead": {
                key: {
                    label: median(batch[key]) / 100 for label, batch in samples.items()
                }
                for key in TIMED
            },
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("native", "pglite"), default="native")
    measure(Path(__file__).resolve().parent, parser.parse_args().engine)
