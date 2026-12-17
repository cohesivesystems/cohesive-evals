"""Replay cumulative CLR and HTTP checks against Lean-authored mappings."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from unittest.mock import patch

from cohesive_evals.evidence import dump, sha
from cohesive_evals.http_client import HttpClient
from cohesive_evals.runtime import capture, host, run, wait
from relations.sequence.http_checks import endpoint_checks
from relations.sequence.qualify import BASELINE, DOTNET, ORACLE, build, named_checks, patch_chain, snapshot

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
    ("pages", "maxSize := 100", "maxSize := 101", "LSM-HTTP-004"),
]


def compile_model(sdk, work, name, mutation=None):
    """Compile a single named definition and admit the framed model before any case runs."""
    source = "import Examples.LoadSearch"
    if mutation:
        source = (HERE / "Search.lean").read_text()
        for old, new in mutation:
            if source.count(old) != 1:
                raise ValueError(f"Missing or ambiguous mutation {old}")
            source = source.replace(old, new)
    stem = f"{name}Defect" if mutation else name
    entry = work / f"{stem}.lean"
    if name == "dispatch":
        export = "exportEdit"
    elif name in ("pages", "control"):
        export = f"regional.exportSqlite Search.databases (some Search.{name})"
    elif name == "regional":
        export = "regional.exportSqlite Search.databases"
    else:
        export = f"{name}.exportModel"
    entry.write_text(source + f"\ndef main : IO Unit := Search.{export}\n")
    artifact = work / f"{stem}.cohesive"
    mode = "mapping-update" if name == "dispatch" else "mapping"
    run(sdk / "rust/target/debug/cohesive", mode, entry, artifact, cwd=sdk / "lean")
    return artifact


def fixture(work, step, runtime, summary, artifact):
    """Use only the reference DTOs, project and frozen cases. Replace the reference services."""
    workspace = work / f"case-{step}"
    # Keep the stock step-five scaffold. The reference endpoint must never serve the probe.
    mode = "baseline" if step >= 5 else "reference"
    snapshot("conventional", workspace, patch_chain("conventional", min(step, 5), mode), step)
    if step == 6:
        application = workspace / "src/LoadSearch.Application"
        (application / "LoadEditMapping.cs").unlink()
        shutil.copyfile(HERE / "DatabaseLoadEditor.cs", application / "DatabaseLoadEditor.cs")
    shutil.copyfile(HERE / "Bridge.cs", workspace / "src/LoadSearch.Application/LoadSearchService.cs")
    if step >= 3:
        shutil.copyfile(HERE / "StopArrays.cs", workspace / "src/LoadSearch.Application/StopArrays.cs")
    if step >= 4:
        shutil.copyfile(HERE / "DatabaseLoadSearch.cs", workspace / "src/LoadSearch.Application/DatabaseLoadSearch.cs")
    oracle = work / f"checks-{step}"
    oracle.mkdir()
    files = ["LoadSearch.Oracle.csproj", "OracleModels.cs", "BehavioralChecks.cs",
             "EquipmentTypeChecks.cs", "StopsChecks.cs", "DatabaseRegionChecks.cs", "DispatchNoteChecks.cs"]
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


def http(dll, runtime, artifact, mode="reference"):
    """Run the shared HTTP grader directly against Rust on two freshly seeded databases."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        run(DOTNET, dll, "--seed-database", root, cwd=root)
        operations, customers = root / "operations.db", root / "customers.db"
        env = dict(os.environ, COHESIVE_ADDR="127.0.0.1:0", COHESIVE_RESOURCE_operations=str(operations),
                   COHESIVE_RESOURCE_directory=str(customers))

        def listening():
            """Read the ephemeral listener address from this invocation's own log."""
            return re.search(rb"^listening (http://127[.]0[.]0[.]1:[0-9]+) ", (root / "host.log").read_bytes(), re.M)

        with host([runtime, "mapping-serve", artifact], root, root, env) as process:
            url = wait(process, listening, "Rust mapping listener").group(1).decode()
            client = HttpClient(url)
            checks = endpoint_checks(lambda path: client.request("GET", path), operations, customers, mode)
    if set(checks) != {f"LSM-HTTP-{i:03}" for i in range(1, 8)} or not all(isinstance(v, bool) for v in checks.values()):
        raise ValueError(f"Invalid HTTP results: {checks}")
    return checks


def writes(dll, runtime, artifact, failures=()):
    """Run the unchanged independent storage scorer against fresh files for each program."""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        with patch.dict(os.environ, LSM_RUNTIME=str(runtime), LSM_EDIT=str(artifact)):
            return named_checks(root, dll, root, "dispatch-note", "LSM-WRITE", failures, arguments=(root,))


def dispatch(sdk, work, runtime, summary, pages):
    """Keep all earlier checks and expose the same omitted assignment as the C# defect."""
    artifact = compile_model(sdk, work, "dispatch")
    dll, visible = fixture(work, 6, runtime, summary, pages)
    checks = observe(dll, runtime, summary, pages, 6)
    checks.update(http(dll, runtime, pages))
    checks.update(writes(dll, runtime, artifact))
    if not all(checks.values()):
        raise ValueError(f"Dispatch regression: {checks}")
    # Dropping the column also drops its now-unused placement alias.
    defect = compile_model(sdk, work, "dispatch", [
        (" note := e.dispatchNote", ""), (' [("note", "dispatch_note")]', "")])
    negative = writes(dll, runtime, defect, failures=(1, 2, 3))
    return dict(artifact=sha(artifact), visible=visible, passed=sorted(checks),
                detected=sorted(k for k, ok in negative.items() if not ok), mutant=sha(defect),
                readArtifact=sha(pages), editor=sha(HERE / "DatabaseLoadEditor.cs"),
                grader=sha(ORACLE / "src/LoadSearch.Oracle/DispatchNoteChecks.cs"),
                plan=json.loads(capture(runtime, "mapping-update-explain", artifact)))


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
        if step == 5:
            plan = json.loads(capture(runtime, "mapping-explain", artifact))
            for field in ("target", "sqlite", "statements", "textParameters"):
                if plan[field] != report["placement"][field]:
                    raise ValueError(f"HTTP binding changed {field}")
            report["http"] = dict(page=plan["page"], revision=plan["revision"],
                                  grader=sha(HERE.parent / "http_checks.py"))
            checks.update(http(dll, runtime, artifact))
            control = compile_model(sdk, work, "control")
            alternative = observe(dll, runtime, summary, control, step)
            alternative.update(http(dll, runtime, control, "control"))
            if not all(alternative.values()):
                raise ValueError(f"Page-size control: {alternative}")
            # Match the C# overbroad control defect. Only the unrelated-error check should fail.
            broad = compile_model(sdk, work, "control", [('"invalid-query"', '"invalid-page-size"')])
            errors = http(dll, runtime, broad, "control")
            if [k for k, ok in errors.items() if not ok] != ["LSM-HTTP-005"]:
                raise ValueError(f"Unexpected overbroad control results: {errors}")
            report["http"]["control"] = dict(artifact=sha(control), passed=sorted(alternative),
                                              mutant=sha(broad), detected="LSM-HTTP-005")
        if not all(checks.values()):
            raise ValueError(f"{model}: {checks}")
        defect = compile_model(sdk, work, model, [(old, new)])
        negative = http(dll, runtime, defect) if step == 5 else observe(dll, runtime, summary, defect, step)
        if step == 5 and [k for k, ok in negative.items() if not ok] != [witness]:
            raise ValueError(f"Unexpected page-size defect results: {negative}")
        if negative[witness]:
            raise ValueError(f"Undetected mutation in {model}")
        report["stages"][model] = dict(artifact=sha(artifact), visible=visible, passed=sorted(checks),
                                      detected=witness, mutant=sha(defect))
    report["stages"]["dispatch"] = dispatch(sdk, work, runtime, summary, work / "pages.cohesive")
    checked(sdk)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path, help="Disposable SDK build directory")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as directory:
        dump(args.output, probe(args.sdk.resolve(), Path(directory).resolve()))
