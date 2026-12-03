"""Replay Load Search sequence references and deliberate defects in clean workspaces."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run


ROOT = Path(__file__).resolve().parents[2]
CASE = Path("relations/cases/load-search-mapping/conditions")
ORACLE = ROOT / "relations/oracle/load-search-mapping"
BASELINE = "170bf2e533f3ce80f8e81ff30ce0ed5242b2b3c2"
DOTNET = os.environ.get("DOTNET_CLI", "dotnet")


def snapshot(condition, workspace, patches):
    """Export the candidate condition source and apply the exact reference chain."""
    archive = run("git", "archive", f"{BASELINE}:{CASE / condition}", cwd=ROOT, stdout=subprocess.PIPE)
    workspace.mkdir()
    run("tar", "-xf", "-", "-C", workspace, input=archive.stdout)
    for patch in patches:
        run("git", "apply", "--whitespace=error-all", patch, cwd=workspace)


def build(workspace, oracle, report_dir):
    """Locked restore, build and run visible tests. Preserve logs on any development failure."""
    def dotnet(label, *arguments):
        """Record one .NET command and classify failure separately from assertions."""
        with (report_dir / f"{label}.log").open("wb") as log:
            try:
                run(DOTNET, *arguments, "-m:1", "-p:UseSharedCompilation=false", "-nr:false",
                    cwd=workspace, stdout=log, stderr=subprocess.STDOUT, timeout=180)
            except AdapterError as error:
                raise AdapterError("build", f"{label}: {log.name}: {error}") from error

    nuget = workspace / "NuGet.config"
    dotnet("restore", "restore", "LoadSearch.slnx", "--locked-mode", "--configfile", nuget)
    dotnet("build", "build", "LoadSearch.slnx", "--no-restore")
    dotnet("visible-tests", "test", "LoadSearch.slnx", "--no-build", "--no-restore")
    dotnet("oracle-build", "build", oracle / "LoadSearch.Oracle.csproj", "--configfile", nuget,
           f"-p:SubmissionRoot={workspace}", "-p:SequenceStep=2")


def observe(workspace, dll, report_dir, name, *arguments):
    """Read one scoring report. Process crashes and invalid JSON have no behavioral verdict."""
    try:
        result = subprocess.run([DOTNET, dll, *arguments], cwd=workspace, text=True,
                                capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise AdapterError("infrastructure", f"{name}: {error}") from error
    (report_dir / f"{name}.log").write_text(result.stdout + result.stderr)
    if result.returncode not in (0, 1):
        raise AdapterError("infrastructure", f"{name}: process exit {result.returncode}")
    try:
        return result.returncode, json.loads(result.stdout)
    except ValueError as error:
        raise AdapterError("protocol", f"{name}: invalid scoring report") from error


def qualify(output, conditions):
    """Verify both positive references and the named always-null failures cumulatively."""
    references = ROOT / "relations/sequence/references/02-equipment-type"
    results = []
    for condition in conditions:
        original_name = "LSM-QUAL-GOOD-COH.patch" if condition == "cohesive" else "LSM-QUAL-GOOD-CONV.patch"
        original = ORACLE / "qualification/patches" / condition / original_name
        for mode in ("reference", "always-null"):
            patches = [original, references / f"{condition}.patch"]
            if mode == "always-null":
                patches.append(references / f"{condition}-always-null.patch")
            report_dir = output / f"{condition}-{mode}"
            report_dir.mkdir()
            workspace = report_dir / "workspace"
            snapshot(condition, workspace, patches)
            oracle = report_dir / "oracle"
            shutil.copytree(ORACLE / "src/LoadSearch.Oracle", oracle, ignore=shutil.ignore_patterns("bin", "obj"))
            build(workspace, oracle, report_dir)
            dll = oracle / "bin/Debug/net10.0/LoadSearch.Oracle.dll"
            earlier_exit, earlier = observe(workspace, dll, report_dir, "equipment-optional",
                                            "--condition", condition, "--submission-root", workspace)
            earlier_checks = {entry["id"]: entry["status"] for entry in earlier["obligations"]}
            earlier_ids = {f"REL-EVAL-{index:03}" for index in range(1, 9)}
            if earlier_exit or earlier["treatmentIntegrity"] != "passed" or earlier_checks != dict.fromkeys(earlier_ids, "passed"):
                raise RuntimeError(f"{report_dir}: step 1 failed")
            type_exit, type_checks = observe(workspace, dll, report_dir, "equipment-type", "--equipment-type")
            expected = {f"LSM-TYPE-{index:03}": True for index in range(1, 6)}
            if mode == "always-null":
                expected["LSM-TYPE-001"] = False
            if type_exit != int(mode == "always-null") or type_checks != expected:
                raise RuntimeError(f"{report_dir}: unexpected step 2 verdicts {type_checks}")
            results.append({"condition": condition, "mode": mode,
                            "patches": [{"path": str(p.relative_to(ROOT)), "sha256": sha(p)} for p in patches],
                            "earlierObligations": earlier_checks, "equipmentTypeChecks": type_checks})
            print(f"{condition} {mode}: matched expected step 1 and step 2 verdicts", flush=True)
    dump(output / "qualification.json", {"baseline": BASELINE, "runs": results})


def main():
    """Run the qualification in a new evidence directory. Existing runs are immutable."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--condition", choices=("conventional", "cohesive"))
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir()
    qualify(output, (args.condition,) if args.condition else ("conventional", "cohesive"))


if __name__ == "__main__":
    main()
