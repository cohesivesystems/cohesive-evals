"""Randomize guide availability within three blocks on a single default-layout SDK build."""
import argparse
import asyncio
from pathlib import Path
import random
import subprocess
import sys
import xml.etree.ElementTree as ET

import author
from campaign import HERE, prepare_net
from cohesive_evals.evidence import dump, read_json
from collect import MODELS
from guided import prepare
from participant import SDK, files

REVISION = "faa7818cd315d3be2970193c2263c90bfd04489b"
SEED = 2542314510


def schedule():
    """Assign the four provider and guide combinations randomly to launch slots in each block."""
    rng = random.Random(SEED)
    blocks = []
    for _ in range(3):
        cells = [f"{provider}-{condition}" for provider in MODELS for condition in ("on", "off")]
        rng.shuffle(cells)
        blocks.append(cells)
    return blocks


def workspace(folder, root, condition):
    """Use identical project files, excluding subdirectory sources regardless of guide availability."""
    if condition == "on":
        work, feed, request = prepare(folder, "parent", root / "build", root / "sdk/eng/examples/rooted-page")
    else:
        work, feed, request = prepare_net(folder, "parent", root / "build")
    project = work / "Search.csproj"
    tree = ET.parse(project)
    if condition == "off":
        exclusion = ET.SubElement(tree.find("ItemGroup"), "Compile")
    else:
        exclusion = tree.find("ItemGroup/Compile")
    exclusion.set("Remove", "*/**/*.cs")
    tree.write(project)
    return work, feed, request


async def attempt(args):
    """Dispatch one independent author with the established limits, isolation and submission rules."""
    args.provider, condition = args.folder.name.split("-")
    args.stage = 7
    args.arm = "parent"
    work, feed, request = workspace(args.folder, args.root, condition)
    await author.dispatch(args, work, request, SDK, ["-v", f"{feed}:/feed:ro"],
                          {**files(work), **files(feed)}, "Search.cs")


def launch(root, binary):
    """Freeze the order before starting isolated workers. Wait for a complete block before advancing."""
    if read_json(root / "reference/grade.json")["kind"] != "passed":
        raise ValueError("Reference must qualify before randomization")
    plan = root / "schedule.json"
    if plan.exists():
        raise FileExistsError(plan)
    dump(plan, schedule())
    for index, cells in enumerate(schedule(), 1):
        block = root / str(index)
        block.mkdir()
        workers = []
        for cell in cells:
            folder = block / cell
            with folder.with_suffix(".log").open("w") as log:
                worker = subprocess.Popen([sys.executable, HERE / "randomized.py", root, binary, folder],
                                          stdout=log, stderr=subprocess.STDOUT)
            workers.append(worker)
            print(index, cell, flush=True)
        statuses = [worker.wait() for worker in workers]
        if any(statuses):
            raise RuntimeError(f"Check author logs for block {index}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    if args.folder:
        asyncio.run(attempt(args))
    else:
        launch(args.root.resolve(), args.binary)
