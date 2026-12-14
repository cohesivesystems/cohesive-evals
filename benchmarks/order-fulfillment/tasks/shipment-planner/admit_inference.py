"""Extend the disconnected authoring feeds with the same official inference library and the full native runtime release."""
import argparse
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"driver"))
from participant import files, stage_packages
from sdk_release import checked


def prepare(root, output, release):
    """Preserve the first admission and install published packages in new source copies before dispatch."""
    manifest = checked(release/"dependency-manifest.json", "77b6dafeb53fe8f38f420ec5b05e9b158872a99f183dcf5b8b55d331f212b9a2")
    for arm in ("conventional", "cohesive", "cohesive-mcp"):
        evidence = HERE/"evidence"/arm
        checkpoint = evidence/"checkpoint.json"
        facts = json.loads(checkpoint.read_text())
        src = root/arm/"work"
        if files(src) != facts["source"]:
            raise ValueError(f"Original {arm} source does not match the frozen admission")
        work = output/arm/"work"
        shutil.copytree(src, work)
        feed = work/"packages"
        stage_packages(HERE/"inference.lock.json", feed, Path.home()/".nuget/packages", feed)
        if arm != "conventional":
            for entry in json.loads(manifest.read_text())["packages"]:
                dest = feed / entry["file"]
                if not dest.exists():
                    shutil.copyfile(checked(release/dest.name, entry["sha256"]), dest)
        facts["source"] = files(work)
        checkpoint.write_text(json.dumps(facts, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "output", "release"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.root, args.output, args.release)
