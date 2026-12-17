"""Replay the four cumulative CLR behavioral suites against Lean-authored mappings."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture, run
from relations.sequence.qualify import BASELINE, DOTNET, ORACLE, build, patch_chain, snapshot

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "benchmarks/order-fulfillment/tasks/ranked/lean-rust"))
from build import checked

# Each mutation is another well-typed program. A crash or build failure never
# counts as detecting a domain defect.
MODELS = [
    ("optionalEquipment", "nullable := [path% equipmentId]", "nullable := []", "LSM-BHV-002"),
    ("equipmentType", "equipmentType := e.equipmentType", "equipmentType := e.number", "LSM-TYPE-001"),
    ("orderedStops", "id := s.id", "id := s.loadId", "LSM-STOPS-002"),
    ("regional", '("region", path% region)', '("region", path% name)', "LSM-REGION-002"),
]


def compile_model(sdk, work, name, mutation=None):
    """Compile a single named definition and admit the framed model before any case runs."""
    source = "import Examples.LoadSearch"
    if mutation:
        source = (HERE / "Search.lean").read_text()
        old, new = mutation
        if source.count(old) != 1:
            raise ValueError(f"Missing or ambiguous mutation {old}")
        source = source.replace(old, new)
    stem = f"{name}Defect" if mutation else name
    entry = work / f"{stem}.lean"
    export = "exportSqlite Search.databases" if name == "regional" else "exportModel"
    entry.write_text(source + f"\ndef main : IO Unit := Search.{name}.{export}\n")
    artifact = work / f"{stem}.cohesive"
    run(sdk / "rust/target/debug/cohesive", "mapping", entry, artifact, cwd=sdk / "lean")
    return artifact


def fixture(work, step, runtime, summary, artifact):
    """Use only the reference DTOs, project and frozen cases. Replace the reference services."""
    workspace = work / f"case-{step}"
    snapshot("conventional", workspace, patch_chain("conventional", step, "reference"), step)
    shutil.copyfile(HERE / "Bridge.cs", workspace / "src/LoadSearch.Application/LoadSearchService.cs")
    if step >= 3:
        shutil.copyfile(HERE / "StopArrays.cs", workspace / "src/LoadSearch.Application/StopArrays.cs")
    if step >= 4:
        shutil.copyfile(HERE / "DatabaseLoadSearch.cs", workspace / "src/LoadSearch.Application/DatabaseLoadSearch.cs")
    oracle = work / f"checks-{step}"
    oracle.mkdir()
    files = ["LoadSearch.Oracle.csproj", "OracleModels.cs", "BehavioralChecks.cs",
             "EquipmentTypeChecks.cs", "StopsChecks.cs", "DatabaseRegionChecks.cs"]
    for name in files:
        shutil.copyfile(ORACLE / "src/LoadSearch.Oracle" / name, oracle / name)
    shutil.copyfile(HERE / "Runner.cs", oracle / "Program.cs")
    # The existing visible-test driver launches dotnet from the copied solution.
    # Scope the fixture environment to that subprocess tree and restore it on failure.
    try:
        with patch.dict(os.environ, LSM_RUNTIME=str(runtime), LSM_SUMMARY=str(summary),
                        LSM_SEARCH=str(artifact)):
            visible = build(workspace, oracle, oracle, step)
    except Exception:
        for log in sorted(oracle.glob("*.log")):
            print(log.name, log.read_text(errors="replace")[-1200:], file=sys.stderr)
        raise
    return oracle / "bin/Debug/net10.0/LoadSearch.Oracle.dll", visible


def observe(dll, runtime, summary, artifact, step):
    """Require the exact frozen check IDs and a boolean outcome from each case."""
    env = dict(os.environ, LSM_RUNTIME=str(runtime), LSM_SUMMARY=str(summary), LSM_SEARCH=str(artifact))
    # Both the reference and defect must start with fresh files. Each suite
    # reuses one service across the edit, subsequent reads and deletion.
    with tempfile.TemporaryDirectory() as directory:
        output = capture(DOTNET, dll, Path(directory).resolve(), env=env, timeout=30)
    suites = [("BHV", 6), ("TYPE", 5), ("STOPS", 5), ("REGION", 5)][:step]
    checks = {}
    for line, (group, count) in zip(output.splitlines(), suites, strict=True):
        values = json.loads(line)
        expected = {f"LSM-{group}-{n:03}" for n in range(1, count + 1)}
        if set(values) != expected or not all(isinstance(v, bool) for v in values.values()):
            raise ValueError(f"Invalid {group} results")
        checks.update(values)
    return checks


def probe(sdk, work):
    """Run retained checks at each revision and require the negative control to be detected."""
    info = checked(sdk)
    lean = sdk / "lean"
    shutil.copyfile(HERE / "Search.lean", lean / "Examples/LoadSearch.lean")
    run("lake", "build", "Examples.LoadSearch", cwd=lean, timeout=600)
    runtime = sdk / "rust/target/debug/cohesive-runtime"
    summary = compile_model(sdk, work, "summary")
    report = dict(baseline=BASELINE, host=sha(runtime), summary=sha(summary), source=sha(HERE / "Search.lean"),
                  sdk=info["sdk"], archive=info["archive"], bridge=sha(HERE / "Bridge.cs"),
                  runner=sha(HERE / "Runner.cs"), arrays=sha(HERE / "StopArrays.cs"),
                  database=sha(HERE / "DatabaseLoadSearch.cs"), stages={})
    for step, (model, old, new, witness) in enumerate(MODELS, 1):
        artifact = compile_model(sdk, work, model)
        if step == 4:
            plan = json.loads(capture(runtime, "mapping-explain", artifact))
            reads = [(s["domain"], s["inputs"]) for s in plan["statements"]]
            if reads != [("operations", ["loads", "equipment", "stops"]), ("directory", ["customers"])]:
                raise ValueError(f"Wrong snapshot boundaries: {reads}")
            report["placement"] = plan
        dll, visible = fixture(work, step, runtime, summary, artifact)
        checks = observe(dll, runtime, summary, artifact, step)
        if not all(checks.values()):
            raise ValueError(f"{model}: {checks}")
        defect = compile_model(sdk, work, model, (old, new))
        negative = observe(dll, runtime, summary, defect, step)
        if negative[witness]:
            raise ValueError(f"Undetected mutation in {model}")
        report["stages"][model] = dict(artifact=sha(artifact), visible=visible, passed=sorted(checks),
                                      detected=witness, mutant=sha(defect))
    checked(sdk)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path, help="Disposable SDK build directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        dump(args.output, probe(args.sdk.resolve(), Path(directory).resolve()))
