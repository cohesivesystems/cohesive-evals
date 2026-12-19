"""Grade a sealed evolution submission in an isolated database sandbox."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET

import grade
from turn import verify
from freeze import HERE, SDK
from evolution.qualify import FEATURES, checks, stage_source
from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.runtime import capture


def project(work, packet, matrix, entry, source):
    """Combine the participant project with verified scoring files. Exclude all author build outputs."""
    arm = entry["arm"]
    stage = entry["stage"]
    key = arm.lower() + str(stage)
    conditions = read_json(HERE / "qualified.json")["conditions"]
    for name in ("Contract.cs", "SchemaChanges.cs", "packages.lock.json"):
        shutil.copyfile(packet / name, work / name)
    tree = ET.parse(packet / "Search.csproj")
    props = tree.find("PropertyGroup")
    ET.SubElement(props, "OutputType").text = "Exe"
    flags = ["REFERENCE", *FEATURES[:stage - 8]]
    if arm == "Cohesive":
        flags.append("COHESIVE")
    ET.SubElement(props, "DefineConstants").text = ";".join(flags)
    tree.write(work / "LoadSearch.csproj")
    scorer = matrix / key / "scorer/Program.cs"
    if sha(scorer) != conditions["cases"][key]["scorer"]:
        raise ValueError("Wrong scoring program")
    shutil.copyfile(scorer, work / "Program.cs")
    for path in (HERE / "scorer/Probe.cs", HERE / "scorer/Reopen.cs", HERE.parent / "scorer/Schema.cs"):
        if sha(path) != conditions["inputs"][str(path.relative_to(HERE.parent.parent))]:
            raise ValueError(f"Changed scorer file {path.name}")
        shutil.copyfile(path, work / path.name)
    if (work / "SchemaChanges.cs").read_text() != stage_source(HERE / "SchemaChanges.cs", stage):
        raise ValueError("Wrong schema")
    shutil.copyfile(source, work / "Search.cs")


def evaluate(root, matrix, runs, entry, output, calibration=False, observer=None):
    """Check the source receipt and preserve build, runtime and observation failures separately."""
    arm, stage, name = entry["arm"], entry["stage"], entry["name"]
    key = arm.lower() + str(stage)
    conditions = read_json(HERE / "qualified.json")["conditions"]
    source = runs / name / "submission.cs"
    if calibration:
        source = matrix / key / "references" / f"{arm}.cs"
        expected = conditions["cases"][key]["source"]
    else:
        receipt = read_json(source.parent / "receipt.json")
        if receipt["name"] != name:
            raise ValueError("Wrong author receipt")
        expected = receipt["source"]
    if source.is_symlink() or sha(source) != expected:
        raise ValueError("Changed source")
    output.mkdir(parents=True)
    record = dict(name=name, calibration=calibration, source=expected, scorer=conditions["cases"][key]["scorer"])
    with ExitStack() as stack:
        work = Path(stack.enter_context(TemporaryDirectory()))
        project(work, root / f"{arm}{stage}/work", matrix, entry, source)
        if observer is not None:
            observer(work)
            record["diagnosticProbe"] = sha(work / "Probe.cs")
        record["images"] = {image: capture("docker", "image", "inspect", image, "--format", "{{.Id}}")
                            for image in (grade.IMAGE, grade.MONGO, SDK)}
        # The shared twelve-input runner owns the first eleven checks and the database lifecycle.
        result = grade.exercise(stack, work, root / arm / "feed", output, arm, 7,
                                extra_checks=tuple(checks(stage)[11:]), reopen=True)
        record.update(result)
    dump(output / "grade.json", record)
    print(name, record["kind"], record.get("verdicts", {}).get("failed"), flush=True)
    if calibration and record["kind"] != "passed":
        raise RuntimeError("Reference failed in disconnected sandbox")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--calibrate", action="store_true")
    args = parser.parse_args()
    manifest = verify(args.root)
    for row in manifest["schedule"]:
        target = args.output / row["name"]
        if args.calibrate:
            target = args.output / (row["arm"] + str(row["stage"]))
        elif not (args.runs / row["name"] / "receipt.json").exists():
            continue
        if not (target / "grade.json").exists():
            evaluate(args.root.resolve(), args.matrix, args.runs, row, target, args.calibrate)
