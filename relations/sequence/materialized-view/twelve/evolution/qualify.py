"""Compile and exercise the evolving C# references against isolated SQL and Mongo stores."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
TWELVE = HERE.parent
sys.path.insert(0, str(TWELVE))
from indexed_sources import adapter_project
from compare import compile_sdk
from defects import FAULTS, seed
from qualify import CHECKS, pilot
from cohesive_evals.errors import AdapterError
from cohesive_evals.evidence import sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture, run

SDK = "32fae869298d3abaa00a52682760744895278397"
FEATURES = ("MANAGERS", "ALIASES", "ASSIGNMENTS", "ACTIVE", "SHIPMENT_NOTES", "ROUTES")
ARMS = ("Conventional", "Cohesive")


def stage_source(path, stage):
    """Select only the requested checkpoint, rejecting unrecognized feature guards."""
    active = {"REFERENCE", *FEATURES[:stage - 8]} if stage >= 8 else set()
    enabled = [True]
    lines = []
    for line in path.read_text().splitlines(keepends=True):
        if line.startswith("#if "):
            flag = line.split()[1]
            if flag.lstrip("!") not in ("REFERENCE", *FEATURES):
                raise ValueError(flag)
            enabled.append(enabled[-1] and ((flag.lstrip("!") in active) != flag.startswith("!")))
        elif line.startswith("#else"):
            enabled[-1] = enabled[-2] and not enabled[-1]
        elif line.startswith("#endif"):
            enabled.pop()
        elif enabled[-1]:
            lines.append(line)
    if enabled != [True]:
        raise ValueError(f"Unclosed feature guard in {path}")
    return "".join(lines)


def observer_controls(folder):
    """Exercise the driver callback on synthetic parameters before grading either arm."""
    folder.mkdir()
    project = ET.parse(TWELVE.parent / "LoadSearch.csproj")
    project.find("ItemGroup/Compile").set("Include", "Program.cs;Probe.cs")
    project.write(folder / "Controls.csproj")
    shutil.copyfile(HERE / "scorer/Probe.cs", folder / "Probe.cs")
    # Reuse the frozen 30 controls, now against the native observer and current pair assertion.
    program = (HERE / "pilot/names/ObserverControls.cs.txt").read_text()
    assertion = next(line for line in (HERE / "cases/10.cs.txt").read_text().splitlines()
                     if "Require(probe.HasAliasPairs(" in line)
    program = program.replace("// Insert the unchanged EV-10-1 pair assertion here.", assertion)
    extra = (HERE / "scorer/SqlControls.cs.txt").read_text()
    program = program.replace("Console.WriteLine(", extra + "\nConsole.WriteLine(")
    (folder / "Program.cs").write_text(program)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", cwd=folder)
    outcome = capture("dotnet", "bin/Release/net10.0/Controls.dll", cwd=folder)
    return int(outcome.split()[0])


def build(folder, adapter, arm, stage, faulty, submission):
    """Stage one editable source and shared contract. Keep compilation errors separate."""
    target = folder
    if arm == "Cohesive":
        folder = folder.with_name(folder.name + "-template")
    folder.mkdir()
    refs = folder / "references"
    refs.mkdir()
    if stage == 7 and arm == "Conventional":
        source = (TWELVE / "references/Conventional.cs").read_text()
    else:
        helper = "Inputs.cs" if arm == "Conventional" else "EntryPoints.cs"
        source = stage_source(HERE / f"references/{arm}.cs", stage)
        source += "\n" + stage_source(HERE / "references" / helper, stage)
    contract = (TWELVE / "Contract.cs").read_text() if stage == 7 else stage_source(HERE / "Contract.cs", stage)
    if submission:
        source = submission.read_text()
    elif faulty:
        source = seed(source, stage, arm)
    (folder / "Contract.cs").write_text(contract)
    (refs / f"{arm}.cs").write_text(source)
    scorer = folder / "scorer"
    shutil.copytree(HERE / "scorer", scorer)
    shutil.copy(TWELVE / "scorer/Schema.cs", scorer)
    if stage >= 8:
        schema = stage_source(HERE / "SchemaChanges.cs", stage)
        (scorer / "SchemaChanges.cs").write_text(schema)
    program = scorer / "Program.cs"
    holdout = (TWELVE / "authors/Holdout.cs.txt").read_text()
    holdout = holdout.replace('expected["F"] = new(', 'expected["F"] = Original(')
    if stage >= 13:
        holdout = holdout.replace("'A','memo-'", "'1','memo-'")
    parts = ["base", *range(8, stage + 1)] if stage >= 8 else []
    cases = "\n".join((HERE / f"cases/{part}.cs.txt").read_text() for part in parts)
    template = program.read_text().replace("    // HOLDOUT", holdout)
    program.write_text(template.replace("    // EVOLUTION", cases))
    project = ET.parse(TWELVE.parent / "LoadSearch.csproj")
    flags = ["REFERENCE", *FEATURES[:stage - 8]] if stage >= 8 else []
    constants = ET.SubElement(project.find("PropertyGroup"), "DefineConstants")
    constants.text = ";".join(["$(DefineConstants)", *flags])
    if arm == "Cohesive":
        mongo = adapter.parents[1] / "Cohesive.Adapters.MongoDB/Cohesive.Adapters.MongoDB.csproj"
        ET.SubElement(project.find("ItemGroup"), "ProjectReference", Include=str(mongo))
    project.write(folder / "LoadSearch.csproj")
    try:
        if arm == "Cohesive":
            compile_sdk(target, folder, adapter)
        else:
            with (folder / "build.log").open("w") as log:
                run("dotnet", "build", "-c", "Release", "-p:Variant=" + arm, "-p:NuGetAudit=false",
                    cwd=folder, stdout=log, stderr=subprocess.STDOUT)
    except AdapterError as error:
        if isinstance(error.__cause__, subprocess.CalledProcessError):
            raise AdapterError("build", f"See {target / 'build.log'}") from error
        raise


def checks(stage):
    """Read stable case IDs from the approved table, keeping the inherited schedule first."""
    baseline = [*CHECKS, "siblings", "move-delete", "fanout-retry"]
    text = (HERE / "obligations.md").read_text()
    ids = re.findall(r"^\| (EV-(BASE|\d+)-\d+) ", text, re.MULTILINE)
    if len({name for name, _ in ids}) != len(ids) or not ids:
        raise ValueError("Missing or duplicate obligations")
    return baseline + [name for name, step in ids if stage >= (8 if step == "BASE" else int(step))]


def grade(session, port, adapter, arm, stage, faulty, submission):
    """Score a fresh application against its own database and require a complete ordered verdict."""
    fault, expected = FAULTS[stage] if faulty else (None, None)
    name = arm.lower() + str(stage) + ("_fault" if faulty else "")
    folder = session.output / name
    session.condition = "build-" + name
    build(folder, adapter, arm, stage, faulty, submission)
    session.condition = name
    capture("docker", "exec", session.container, "createdb", "-U", "postgres", name)
    path = folder / "result.log"
    pilot.run_scorer(session, port, folder, name, path, "reference")
    result = json.loads(path.read_text())
    schedule = checks(stage)
    failed = result["failed"]
    if failed is not None and failed not in schedule:
        raise AdapterError("protocol", f"Unknown case {failed}")
    end = schedule.index(failed) if failed else len(schedule)
    if result["passed"] != schedule[:end]:
        raise AdapterError("protocol", f"Incomplete schedule in {path}")
    result.update(fault=fault, unexecuted=schedule[end + 1:], source=sha(folder / f"references/{arm}.cs"),
                  contract=sha(folder / "Contract.cs"), scorer=sha(folder / "scorer/Program.cs"))
    print(name, len(result["passed"]), failed, flush=True)
    if failed != expected:
        raise pilot.VerdictError(failed or expected, str(result))
    if not faulty:
        session.condition = name + "_reopen"
        log = folder / "reopen.log"
        pilot.run_scorer(session, port, folder, name, log, "reopen")
        if json.loads(log.read_text()) != {"reopened": True}:
            raise pilot.VerdictError("EV-BASE-1" if stage >= 8 else "recovery", "fresh-process readback")
        result["reopened"] = True
    return name, result


def main(output, sdk, stages, arms, controls, submission):
    """Qualify both arms on the pinned revision and retain the executed inputs and results."""
    with verification_run(output, "evolution", pilot.VerdictError) as session, pilot.mongo(session) as (port, image):
        session.condition = "observer-controls"
        observed = observer_controls(output / "observer-controls")
        session.condition = "sdk"
        adapter = adapter_project(output, sdk, SDK)
        run("git", "archive", "-o", output / "targets.tar", SDK, "eng/PackageReadme.targets", cwd=sdk)
        run("tar", "-xf", output / "targets.tar", "-C", output / SDK)
        results = {}
        for stage in stages:
            for arm in arms:
                for faulty in ([False, True] if controls and stage in FAULTS else [False]):
                    name, result = grade(session, port, adapter, arm, stage, faulty, submission)
                    results[name] = result
        paths = [HERE / name for name in ("Contract.cs", "SchemaChanges.cs", "qualify.py", "defects.py",
                                          "obligations.md", "requirements.md")]
        paths.extend([HERE / "pilot/names/ObserverControls.cs.txt", HERE / "scorer/SqlControls.cs.txt"])
        paths.extend(sorted((HERE / "cases").glob("*.cs.txt")))
        paths.extend(sorted(HERE.glob("*/*.cs")))
        paths.extend(TWELVE / name for name in (
            "scorer/Schema.cs", "authors/Holdout.cs.txt", "Contract.cs", "references/Conventional.cs",
            "indexed_sources.py", "compare.py", "qualify.py"))
        paths.extend([TWELVE.parent / "LoadSearch.csproj", TWELVE.parent / "qualify.py"])
        session.report(dict(sdk=SDK, observerControls=observed, mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={str(p.relative_to(TWELVE.parent)): sha(p) for p in paths}, cases=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--stages", nargs="+", type=int, choices=range(7, 15), default=range(7, 15))
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    parser.add_argument("--clean-only", action="store_true")
    parser.add_argument("--submission", type=Path, help="One trusted, complete Search.cs for one stage and arm")
    args = parser.parse_args()
    if len(set(args.stages)) != len(args.stages) or len(set(args.arms)) != len(args.arms):
        parser.error("Duplicate stage or arm")
    if args.submission and (len(args.stages) != 1 or len(args.arms) != 1):
        parser.error("Select one stage and arm for a submission")
    main(args.output.resolve(), args.sdk.resolve(), args.stages, args.arms,
         not (args.clean_only or args.submission), args.submission)
