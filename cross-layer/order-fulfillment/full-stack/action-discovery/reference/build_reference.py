"""Apply the reviewed host changes and copy the matching command adapters into an admitted source tree."""
import argparse
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def prepare(source, output, arm):
    """Keep the frozen source intact; apply a checked host patch and restore against the pinned feed."""
    shutil.copytree(source, output)
    conventional = arm == "conventional"
    host = output / "src/Fulfillment.Application"
    for filename in ("DispatchActions.cs", "StatelessRules.cs" if conventional else "TransitionRules.cs"):
        shutil.copyfile(HERE / filename, host / filename)
    patch = HERE / ("conventional.patch" if conventional else "cohesive.patch")
    subprocess.run(["git", "apply", str(patch)], cwd=output, check=True)
    subprocess.run(["dotnet", "restore", str(host), "--force-evaluate"], cwd=output, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm")
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.arm)
