"""Run the matched checkpoint's public, offline and inventory gates in evaluator-owned copies."""
import argparse
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from arm_inputs import digest
from checkpoint_pair import LIFECYCLE, Mismatch, qualify_host, verification_run


def qualify(workspaces, checkpoint, output):
    """Attach the hidden suite after export and compare both runs' independent settled observations."""
    with verification_run(output, "lifecycle-tools", Mismatch) as pg:
        oracle = runpy.run_path(str(LIFECYCLE / "grade.py"))
        seed = output / "seed.json"
        seed.write_text(json.dumps(dict(orders=[dict(id="legacy", status="Submitted", remaining=3)],
                                        inventory=[], reservations=[])))
        reports = {}
        observations = []
        for arm in ("cohesive", "cohesive-mcp"):
            folder = output / arm / "cohesive"
            ignore = shutil.ignore_patterns("bin", "obj", "artifacts")
            shutil.copytree(workspaces / arm, folder, ignore=ignore)
            expected = json.loads((workspaces / "participant-hashes.json").read_text())
            actual = {p.relative_to(folder).as_posix(): digest(p) for p in folder.rglob("*") if p.is_file()}
            if actual != expected:
                raise ValueError(f"Input no longer matches the prepared checkpoint: {arm}")
            shutil.copytree(checkpoint / "Suite", folder / "Suite", ignore=ignore)
            project = folder / "Suite/Suite.csproj"
            version = json.loads((folder / "dependency-manifest.json").read_text())["packageVersion"]
            tree = ET.parse(project)
            ref, = tree.findall(".//PackageReference[@Include='Cohesive.Transitions.Assurance']")
            ref.set("Version", f"[{version}]")
            tree.write(project, encoding="unicode")
            subprocess.run(["dotnet", "restore", "--force-evaluate", project], cwd=folder, check=True)
            reports[arm] = qualify_host(folder, arm, pg, output, seed, oracle)
            report = json.loads((output / reports[arm]["invariantReport"]).read_text())
            observations.append(report["invariantSequences"])
        if observations[0] != observations[1]:
            raise Mismatch("mcp-pair/inventory", observations[0], observations[1])
        pg.report(reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("workspaces", "checkpoint", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    qualify(args.workspaces.resolve(), args.checkpoint.resolve(), args.output.resolve())
