"""Apply the reviewed host changes and copy the matching command adapters into an admitted source tree."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent


sys.path.insert(0, str(HERE.parents[1] / "driver"))
from sdk_release import upgrade


def prepare(source, output, arm, feed):
    """Keep the frozen source intact; apply a checked host patch and restore against the pinned feed."""
    shutil.copytree(source, output)
    conventional = arm == "conventional"
    host = output / "src/Fulfillment.Application"
    for filename in ("DispatchActions.cs", "StatelessRules.cs" if conventional else "TransitionRules.cs"):
        shutil.copyfile(HERE / filename, host / filename)
    patch = HERE / ("conventional.patch" if conventional else "cohesive.patch")
    subprocess.run(["git", "apply", str(patch)], cwd=output, check=True)
    if conventional:
        subprocess.run(["dotnet", "restore", str(host), "--force-evaluate"], cwd=output, check=True)
    else:
        if feed is None:
            raise ValueError("Download eval-sdk-6eff41fc and pass its directory with --feed")
        upgrade(output, feed, "b38e6b49",
                "77b6dafeb53fe8f38f420ec5b05e9b158872a99f183dcf5b8b55d331f212b9a2",
                "b0214899a758897f02750a9f2dd215875084df288996504b65143012b863a4d6")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("arm")
    parser.add_argument("--feed", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve(), args.arm, args.feed)
