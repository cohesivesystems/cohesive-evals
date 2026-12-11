"""Replay Load Search sequence references and deliberate defects in clean workspaces."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import dump, sha
from cohesive_evals.runtime import run
from relations.runner.run import visible_result
from .http_checks import check_http


ROOT = Path(__file__).resolve().parents[2]
CASE = Path("relations/cases/load-search-mapping/conditions")
ORACLE = ROOT / "relations/oracle/load-search-mapping"
REFERENCES = ROOT / "relations/sequence/references"
DATABASE_HOST = ROOT / "relations/sequence/setup/04-customer-region/DatabaseLoadSearch.cs"
HTTP_SETUP = ROOT / "relations/sequence/setup/05-http-search"
EDIT_SETUP = ROOT / "relations/sequence/setup/06-dispatch-note"
BASELINE = "170bf2e533f3ce80f8e81ff30ce0ed5242b2b3c2"
DOTNET = os.environ.get("DOTNET_CLI", "dotnet")
INDEXED_SETUP = ROOT / "relations/sequence/setup/01-indexed"
SDK_HASHES = {
    "Cohesive.0.1.0-eval.a74a75cf.nupkg":
        "d8c01cdcb2713ec69391f53b2355e5b3eccdef2fa25b3a5a46b2cef764c470c8",
    "Cohesive.Relations.0.1.0-eval.a74a75cf.nupkg":
        "8a1eb8dd0e56257a905cd33588cfe9857df58cb1d0cfcdcbb926d771375b0a2a",
}


class SubmissionBuildFailure(RuntimeError):
    """A compiler rejected the submission or its public contract."""

    def __init__(self, detail, visible_tests="notEvaluated"):
        """Carry earlier visible-test evidence when the private adapter cannot compile."""
        super().__init__(detail)
        self.visible_tests = visible_tests


def setup_files(condition, step):
    """Select shared scaffolding and the condition-specific host lockfile."""
    if condition == "cohesive":
        for name, expected in SDK_HASHES.items():
            package = INDEXED_SETUP / "sdk" / name
            if sha(package) != expected:
                raise AdapterError("configuration", f"Unexpected indexed SDK package: {name}")
            yield package, Path("packages") / name
    if step >= 4:
        yield DATABASE_HOST, Path("src/LoadSearch.Application") / DATABASE_HOST.name
    if step >= 5:
        project = Path("tools/LoadSearch.Api")
        for name in ("LoadSearch.Api.csproj", "Program.cs"):
            yield HTTP_SETUP / name, project / name
        yield HTTP_SETUP / "locks" / f"{condition}.json", project / "packages.lock.json"
    if step >= 6:
        application = Path("src/LoadSearch.Application")
        yield EDIT_SETUP / "DatabaseLoadEditor.cs", application / "DatabaseLoadEditor.cs"
        yield EDIT_SETUP / condition / "LoadEditMapping.cs", application / "LoadEditMapping.cs"


def snapshot(condition, workspace, patches, step=0):
    """Export the candidate condition source and apply the exact reference chain."""
    archive = run("git", "archive", f"{BASELINE}:{CASE / condition}", cwd=ROOT, stdout=subprocess.PIPE)
    workspace.mkdir()
    run("tar", "-xf", "-", "-C", workspace, input=archive.stdout)
    if condition == "cohesive":
        # Replace the frozen pilot feed only in this freshly exported sequence snapshot.
        for package in (workspace / "packages").glob("*.nupkg"):
            package.unlink()
    for source, destination in setup_files(condition, step):
        target = workspace / destination
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for patch in patches:
        run("git", "apply", "--whitespace=error-all", patch, cwd=workspace)


def build(workspace, oracle, report_dir, check_step, *, require_visible=True):
    """Locked restore, build and run visible tests. Preserve logs on any development failure."""
    def dotnet(label, *arguments):
        """Record one .NET command and classify failure separately from assertions."""
        with (report_dir / f"{label}.log").open("wb") as log:
            try:
                run(DOTNET, *arguments, "-m:1", "-p:UseSharedCompilation=false", "-nr:false",
                    cwd=workspace, stdout=log, stderr=subprocess.STDOUT, timeout=180)
            except AdapterError as error:
                if isinstance(error.__cause__, subprocess.CalledProcessError):
                    return error.__cause__.returncode
                raise AdapterError("infrastructure", f"{label}: {log.name}: {error}") from error
        return 0

    def compile_project(label, project, *extra, visible_tests="notEvaluated"):
        """Separate attributable compiler diagnostics from restore and launcher failures."""
        arguments = ("build", project, "--no-restore", *extra)
        code = dotnet(label, *arguments)
        diagnostics = (report_dir / f"{label}.log").read_text(errors="replace")
        if code and re.search(r'MSB6006: "csc" exited with code (134|139)', diagnostics):
            label += "-retry"
            code = dotnet(label, *arguments)
            diagnostics = (report_dir / f"{label}.log").read_text(errors="replace")
        if code == 1 and re.search(r"\berror (?:CS|FS|BC)\d+\b", diagnostics):
            raise SubmissionBuildFailure(f"{label}: compiler rejected the submitted contract", visible_tests)
        if code:
            raise AdapterError("infrastructure", f"{label}: build process failed without compiler diagnostics")

    nuget = workspace / "NuGet.config"
    if dotnet("restore", "restore", "LoadSearch.slnx", "--locked-mode", "--configfile", nuget):
        raise AdapterError("infrastructure", "Application dependency restore failed")
    compile_project("build", "LoadSearch.slnx")
    visible_dir = report_dir / "visible-results"
    code = dotnet("visible-tests", "test", "LoadSearch.slnx", "--no-build", "--no-restore",
                  "--logger", "trx", "--results-directory", visible_dir)
    visible = visible_result(visible_dir, code)
    if require_visible and visible != "passed":
        raise RuntimeError("Visible tests failed during qualification")
    project = oracle / "LoadSearch.Oracle.csproj"
    extra = (f"-p:SubmissionRoot={workspace}", f"-p:SequenceStep={check_step}")
    if dotnet("oracle-restore", "restore", project, "--configfile", nuget, *extra):
        raise AdapterError("infrastructure", "Oracle dependency restore failed")
    compile_project("oracle-build", project, *extra, visible_tests=visible)
    return visible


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


def patch_chain(condition, step, mode):
    """Resolve the ordered reference ancestry and optional seeded defect."""
    patches = [INDEXED_SETUP / "cohesive.patch"] if condition == "cohesive" else []
    if step == 1 and mode == "baseline":
        return patches
    if condition == "cohesive":
        patches.append(REFERENCES / "01-equipment-optional/cohesive.patch")
    else:
        patches.append(ORACLE / "qualification/patches/conventional/LSM-QUAL-GOOD-CONV.patch")
    if step == 1 or (step == 2 and mode == "baseline"):
        return patches
    equipment_type = REFERENCES / "02-equipment-type"
    patches.append(equipment_type / f"{condition}.patch")
    if mode == "always-null":
        patches.append(equipment_type / f"{condition}-always-null.patch")
    if step >= 3:
        stops = REFERENCES / "03-stops"
        if step > 3 or mode != "baseline":
            patches.append(stops / f"{condition}.patch")
        if mode == "id-order":
            patches.append(stops / f"{condition}-id-order.patch")
    if step >= 4:
        database = REFERENCES / "04-customer-region"
        patches.append(database / f"{condition}-setup.patch")
        if step > 4 or mode != "baseline":
            patches.append(database / f"{condition}.patch")
        if mode == "first-per-customer":
            patches.append(database / "first-per-customer.patch")
    if step >= 5:
        http = REFERENCES / "05-http-search"
        patches.append(http / "host.patch")
        if step > 5 or mode != "baseline":
            patches.append(http / "endpoint.patch")
        if mode == "page-first":
            patches.append(http / "page-first.patch")
        if mode.startswith("control"):
            patches.append(http / "control.patch")
        if mode == "control-overbroad":
            patches.append(http / "control-overbroad.patch")
    if step >= 6 and mode != "baseline":
        edit = REFERENCES / "06-dispatch-note"
        patches.extend((edit / "store-note.patch", edit / f"{condition}.patch"))
        if mode == "omit-write":
            patches.append(edit / "omit-write.patch")
    return patches


def named_checks(workspace, dll, report_dir, name, prefix, failures=(), count=5, arguments=()):
    """Require the full verdict set and the exit code for exactly the expected failures."""
    code, observed = observe(workspace, dll, report_dir, name, f"--{name}", *arguments)
    expected = {f"{prefix}-{index:03}": index not in failures for index in range(1, count + 1)}
    if code != int(bool(failures)) or observed != expected:
        raise RuntimeError(f"{report_dir}: unexpected {name} verdicts {observed}")
    return observed


def qualify(output, conditions, step):
    """Verify both starting checkpoints, references and seeded defects cumulatively."""
    results = []
    defect = {
        2: "always-null", 3: "id-order", 4: "first-per-customer", 5: "page-first", 6: "omit-write",
    }[step]
    modes = ("baseline", "reference", defect)
    if step == 5:
        modes += ("control", "control-overbroad")
    for condition in conditions:
        for mode in modes:
            patches = patch_chain(condition, step, mode)
            report_dir = output / f"{condition}-{mode}"
            report_dir.mkdir()
            workspace = report_dir / "workspace"
            snapshot(condition, workspace, patches, step)
            packages = SDK_HASHES if condition == "cohesive" else {}
            oracle = report_dir / "oracle"
            shutil.copytree(ORACLE / "src/LoadSearch.Oracle", oracle, ignore=shutil.ignore_patterns("bin", "obj"))
            check_step = step - 1 if mode == "baseline" else step
            build(workspace, oracle, report_dir, step if step in (4, 6) else check_step)
            dll = oracle / "bin/Debug/net10.0/LoadSearch.Oracle.dll"
            earlier_exit, earlier = observe(workspace, dll, report_dir, "equipment-optional",
                                            "--condition", condition, "--submission-root", workspace)
            earlier_checks = {entry["id"]: entry["status"] for entry in earlier["obligations"]}
            earlier_ids = {f"REL-EVAL-{index:03}" for index in range(1, 9)}
            if (earlier_exit or earlier["treatmentIntegrity"] != "passed"
                    or earlier_checks != dict.fromkeys(earlier_ids, "passed")):
                raise RuntimeError(f"{report_dir}: step 1 failed")
            record = {
                "condition": condition, "mode": mode, "packages": packages,
                "patches": [{"path": str(p.relative_to(ROOT)), "sha256": sha(p)} for p in patches],
                "earlierObligations": earlier_checks,
            }
            if step >= 4:
                record["setup"] = {str(source.relative_to(ROOT)): sha(source)
                                   for source, _ in setup_files(condition, step)}
            if check_step >= 2:
                record["equipmentTypeChecks"] = named_checks(
                    workspace, dll, report_dir, "equipment-type", "LSM-TYPE",
                    (1,) if mode == "always-null" else ())
            if check_step >= 3:
                record["stopsChecks"] = named_checks(
                    workspace, dll, report_dir, "stops", "LSM-STOPS",
                    (2, 3) if mode == "id-order" else ())
            if step >= 4:
                baseline = step == 4 and mode == "baseline"
                record["regionChecks"] = named_checks(
                    workspace, dll, report_dir, "database-region", "LSM-REGION",
                    (2, 4) if mode == "first-per-customer" else (),
                    count=1 if baseline else 5,
                    arguments=(report_dir, "baseline" if baseline else "reference"))
            if step >= 5:
                observation_mode = mode if step == 5 else "reference"
                observed = check_http(DOTNET, workspace, dll, report_dir, observation_mode)
                failures = {"page-first": {2}, "control-overbroad": {5}}.get(mode, set())
                expected = {"LSM-HTTP-000": True} if observation_mode == "baseline" else {
                    f"LSM-HTTP-{index:03}": index not in failures for index in range(1, 8)
                }
                if observed != expected:
                    raise RuntimeError(f"{report_dir}: unexpected HTTP verdicts {observed}")
                record["httpChecks"] = observed
            if step >= 6:
                edit_data = report_dir / "edit-data"
                edit_data.mkdir()
                arguments = (edit_data, "baseline" if mode == "baseline" else "reference")
                if mode == "baseline":
                    code, observed = observe(workspace, dll, report_dir, "dispatch-note",
                                             "--dispatch-note", *arguments)
                    if code or observed != {"LSM-WRITE-000": True}:
                        raise RuntimeError(f"{report_dir}: existing edit did not preserve the note")
                    record["dispatchNoteChecks"] = observed
                else:
                    record["dispatchNoteChecks"] = named_checks(
                        workspace, dll, report_dir, "dispatch-note", "LSM-WRITE",
                        (1, 2, 3) if mode == "omit-write" else (), arguments=arguments)
            results.append(record)
            print(f"{condition} {mode}: matched expected verdicts through step {check_step}", flush=True)
    dump(output / "qualification.json", {"baseline": BASELINE, "step": step, "runs": results})


def main():
    """Run the qualification in a new evidence directory. Existing runs are immutable."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--step", type=int, choices=(2, 3, 4, 5, 6), default=2)
    parser.add_argument("--condition", choices=("conventional", "cohesive"))
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT):
        parser.error("use an evidence directory outside the source checkout")
    output.mkdir()
    qualify(output, (args.condition,) if args.condition else ("conventional", "cohesive"), args.step)


if __name__ == "__main__":
    main()
