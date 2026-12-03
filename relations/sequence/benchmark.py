"""Measure qualified in-memory Load Search mapping in separate Release processes."""

import argparse
import json
from pathlib import Path
import platform
import shutil
from statistics import median
import subprocess

from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import capture, run
from .qualify import DOTNET, ORACLE, ROOT, install_nested_sdk, patch_chain, setup_files, snapshot


CONDITIONS = ("conventional", "cohesive")


def require_qualification(evidence):
    """Require passing final reference vectors and exact patch/fixture hashes before timing."""
    result = json.loads(evidence.read_text())
    references = {trial["condition"]: trial for trial in result["runs"] if trial["mode"] == "reference"}
    if result["step"] != 6 or set(references) != set(CONDITIONS):
        raise ValueError("Both step 6 references must be qualified before timing")
    sizes = {"equipmentTypeChecks": 5, "stopsChecks": 5, "regionChecks": 5,
             "httpChecks": 7, "dispatchNoteChecks": 5}
    for condition, reference in references.items():
        obligations = reference["earlierObligations"]
        if len(obligations) != 8 or any(value != "passed" for value in obligations.values()):
            raise ValueError(f"{condition}: unqualified optional-equipment obligations")
        for name, count in sizes.items():
            checks = reference[name]
            if len(checks) != count or any(value is not True for value in checks.values()):
                raise ValueError(f"{condition}: unqualified {name}")
        patches = [{"path": str(patch.relative_to(ROOT)), "sha256": sha(patch)}
                   for patch in patch_chain(condition, 6, "reference")]
        assets = {str(source.relative_to(ROOT)): sha(source) for source, _ in setup_files(condition, 6)}
        if reference["patches"] != patches or reference["setup"] != assets:
            raise ValueError(f"{condition}: qualification inputs differ from benchmark inputs")


def prepare(condition, output):
    """Build the exact reference and private benchmark in Release, with a retained build log."""
    folder = output / condition
    folder.mkdir()
    workspace = folder / "workspace"
    snapshot(condition, workspace, patch_chain(condition, 6, "reference"), step=6)
    if condition == "cohesive":
        install_nested_sdk(workspace)
    oracle = folder / "oracle"
    shutil.copytree(ORACLE / "src/LoadSearch.Oracle", oracle, ignore=shutil.ignore_patterns("bin", "obj"))
    with (folder / "build.log").open("wb") as log:
        run(DOTNET, "restore", "LoadSearch.slnx", "--locked-mode", "--configfile", workspace / "NuGet.config",
            cwd=workspace, stdout=log, stderr=subprocess.STDOUT)
        run(DOTNET, "build", oracle / "LoadSearch.Oracle.csproj", "--configuration", "Release",
            "--configfile", workspace / "NuGet.config", f"-p:SubmissionRoot={workspace}",
            "-p:SequenceStep=6", "-m:1", "-p:UseSharedCompilation=false", "-nr:false",
            cwd=workspace, stdout=log, stderr=subprocess.STDOUT)
    return workspace, oracle / "bin/Release/net10.0/LoadSearch.Oracle.dll"


def benchmark(evidence, output):
    """Counterbalance process order. Retain raw stopwatch samples and median rows/second."""
    require_qualification(evidence)
    output.mkdir()
    prepared = {condition: prepare(condition, output) for condition in CONDITIONS}
    reports = []
    for repetition, order in enumerate((CONDITIONS, CONDITIONS[::-1]), 1):
        for condition in order:
            workspace, oracle = prepared[condition]
            report = json.loads(capture(DOTNET, oracle, "--mapping-benchmark", cwd=workspace, timeout=240))
            report.update(condition=condition, repetition=repetition)
            for workload in report["workloads"]:
                rows = workload["size"] * workload["iterations"]
                workload["medianRowsPerSecond"] = median(
                    rows * report["stopwatchFrequency"] / ticks for ticks in workload["elapsedTicks"])
            reports.append(report)
            dump(output / f"{repetition}-{condition}.json", report)
    dump(output / "mapping-benchmark.json", {
        "workload": "LoadSearchService.Execute on preloaded data, including relationship resolution",
        "qualificationSha256": sha(evidence), "hardware": platform.machine(),
        "processor": platform.processor(), "machineModel": capture("sysctl", "-n", "hw.model") if platform.system() == "Darwin" else None,
        "runs": reports,
    })


def main():
    """Run the benchmark in a new output directory, separate from the scored evaluation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("qualification", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("use an evidence directory outside the source checkout")
    benchmark(args.qualification.resolve(), output)


if __name__ == "__main__":
    main()
