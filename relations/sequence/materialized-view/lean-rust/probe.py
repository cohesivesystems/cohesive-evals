"""Replay Load Search stages one through four and require matched failures on private copies."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
from unittest.mock import patch

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.lean_rust import COMPILER, HOST
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run
from prepare import SDK

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from qualify import MONGO, VerdictError, build_locked, mongo, score
from scorer.defects import TARGET, replace, seed

LOGGING = ("postgres", "-c", "logging_collector=on", "-c", "log_destination=jsonlog",
           "-c", "log_statement=all", "-c", "log_disconnections=on")


def checked(sdk):
    """Verify the pinned archive and both binaries before and after scoring."""
    record = read_json(sdk / "build.json")
    if record["sdk"] != SDK:
        raise AdapterError("configuration", "Unexpected SDK revision")
    for key, file in (("archive", "sdk.tar"), ("host", HOST), ("compiler", COMPILER)):
        if record[key] != sha(sdk / file):
            raise AdapterError("configuration", f"Unexpected {key} digest")
    return record


def stage(folder, sdk, number, defect):
    """Stage a private scorer copy with storage names and server-side observation adapters."""
    folder.mkdir()
    for name in ("LoadSearch.csproj", "Contract.cs"):
        shutil.copy(ROOT / name, folder)
    shutil.copy(ROOT / "locks/Conventional.json", folder / "packages.lock.json")
    shutil.copytree(ROOT / "scorer", folder / "scorer", ignore=shutil.ignore_patterns("*.py", "__pycache__"))
    program = folder / "scorer/Program.cs"
    source = replace(program.read_text(), "using var probe = new Probe();",
                     "using var probe = new Probe();\nSearch.Observer = probe; Search.MongoPort = args[1];")
    source = replace(source, ': "documents";', ': "cohesive_paged_documents";')
    program.write_text(replace(source, ': "builds";', ': "cohesive_paged_generations";'))
    (folder / "references").mkdir()
    bridge = (HERE / "Bridge.cs").read_text()
    if defect and number == 2:
        # Apply the same missing-target mutation used on the C# SDK public read.
        read = "public async Task<Document?> GetAsync(string id) =>"
        bridge = replace(bridge, read, "public Task<Document?> GetAsync(string id) => view.GetAsync(id);\n"
                         "    async Task<Document?> Read(string id) =>")
        bridge = replace(seed(bridge, "Cohesive", 2), "await view.GetAsync(id)", "await Read(id)")
    if defect and number == 3:
        # Mirror the scorer's Stop mutation at the delivery boundary.
        bridge = replace(bridge, "new { input, before, after }",
                         "new { input, before = after is Stop ? null : before, after }")
    if defect and number == 4:
        # Corrupt durable dependencies only in the mutant database, before delivery.
        bridge = replace(bridge, "public Task ApplyAsync<T>", "public async Task ApplyAsync<T>")
        bridge = replace(bridge, 'return Run("apply",', """if ((after ?? before) is Facility target)
            await TruncateOwners.Inject(fixture, name, target.Id, size);
        await Run("apply",""")
        bridge += "\n" + (HERE / "TruncateOwners.cs").read_text()
    entrypoint = folder / "references/LeanRust.cs"
    entrypoint.write_text(bridge)
    build_locked(folder, "LeanRust", f"-p:Stage={number}")

    model = (HERE / ("Stage1.lean" if number == 1 else "Search.lean")).read_text()
    if defect and number == 1:
        model = replace(model, 'search.postgres (path% stops) "ops" "stops"', 'search.postgres (path% stops) "ops" "truncated_stops"')
    entry = folder / "Search.lean"
    entry.write_text(model)
    artifact = folder / "view.cohesive"
    run(sdk / COMPILER, "mapping-backfill", entry, artifact, cwd=sdk / "lean")
    return dict(bridge=sha(entrypoint), model=sha(entry), artifact=sha(artifact), program=sha(program))


def probe(sdk, output):
    """Require all cases to pass and the matched mutation to fail the target assertion."""
    with verification_run(output, "load-index", VerdictError, server_args=LOGGING) as session:
        build = checked(sdk)
        cases = []
        with mongo(session) as (port, image), patch.dict(os.environ, MV_HOST=str(sdk / HOST)):
            for number, defect, label in ((1, False, "reference"), (1, True, "truncated"),
                                          (2, False, "enriched"), (2, True, "dropped"),
                                          (3, False, "incremental"), (3, True, "oneowner"),
                                          (4, False, "fanout"), (4, True, "shortpage")):
                session.condition = label
                folder = output / session.condition
                hashes = stage(folder, sdk, number, defect)
                checks = score(session, port, folder, number, None)
                pages = [json.loads(line) for line in (folder / "pages.jsonl").read_text().splitlines()]
                cases.append(dict(condition=session.condition, **hashes, checks=checks, pages=pages))
                dump(output / "observations.json", cases)
                failures = [key for key, value in checks.items() if value != "passed"]
                target = TARGET[number]["id"]
                if not defect and failures:
                    raise VerdictError(failures[0], str(checks))
                if not defect and {"overflowCursor": "B9"} not in pages:
                    raise VerdictError("MV-03", "Unexpected progress after overflowing the second page")
                expected = {1: "persisted document A", 2: "document Q differs from source projection",
                            3: "unexpected root refresh", 4: "unexpected root refresh"}[number]
                if defect and number == 4:
                    removed = [page["truncated"] for page in pages if "truncated" in page]
                    if removed != [["D", "F", "K"], ["F"]]:
                        raise AdapterError("infrastructure", "Unexpected owners removed by storage fault")
                if defect and checks[target] != expected:
                    raise VerdictError(target, str(checks))
        if checked(sdk) != build:
            raise AdapterError("configuration", "Build metadata changed")
        files = [*sorted((ROOT / "scorer").glob("*.cs")), ROOT / "scorer/obligations.json",
                 ROOT / "scorer/defects.py", ROOT / "qualify.py", ROOT / "Contract.cs",
                 ROOT / "LoadSearch.csproj", ROOT / "locks/Conventional.json",
                 HERE / "Bridge.cs", HERE / "TruncateOwners.cs", HERE / "prepare.py", HERE / "probe.py", HERE / "Search.lean", HERE / "Stage1.lean"]
        session.report(dict(build=build, mongoImage=MONGO, mongoImageId=image,
                            builder=sha(ROOT.parents[2] / "cohesive_evals/lean_rust.py"),
                            dotnet=capture("dotnet", "--version"), targets=[TARGET[i]["id"] for i in (1, 2, 3, 4)], cases=cases,
                            inputs={str(f.relative_to(ROOT)): sha(f) for f in files}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.resolve().is_relative_to(ROOT.parents[2]):
        parser.error("Choose a fresh directory outside the repository")
    probe(args.sdk.resolve(), args.output.resolve())
