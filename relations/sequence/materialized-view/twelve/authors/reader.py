"""Pair fresh readers on frozen implementations, with balanced prior authors and shuffled slots."""
import argparse
import asyncio
from pathlib import Path
import random
import shutil
import subprocess
import sys

import author
from campaign import ARMS, HERE, NODE, TS, references
from collect import MODELS
from cohesive_evals.evidence import dump, read_json, sha
from participant import SDK, files

READERS = HERE / "readers"
SEED = 238


def assignment():
    """Use every prior trial index once per arm and alternate source authors within each arm."""
    rng = random.Random(SEED)
    arms = list(ARMS)
    rng.shuffle(arms)
    blocks = []
    for trial in range(1, 4):
        order = arms.copy()
        rng.shuffle(order)
        for start in (0, 3):
            block = []
            for arm in order[start:start + 3]:
                writer = tuple(MODELS)[(arms.index(arm) + trial) % 2]
                for provider in MODELS:
                    block.append(dict(trial=trial, arm=arm, writer=writer, provider=provider))
            rng.shuffle(block)
            blocks.append(block)
    return blocks


def folder_for(root, cell):
    """Return a reader-specific location without exposing author identity in the workspace."""
    return root / str(cell["trial"]) / (cell["provider"] + "-" + cell["arm"])


def original(cell):
    """Require a qualified implementation with the exact hash archived in the prior campaign."""
    directory = HERE / "repeated"
    row, = [r for r in read_json(directory / "results.json")["runs"]
            if (r["trial"], r["arm"], r["provider"]) == (cell["trial"], cell["arm"], cell["writer"])]
    path = directory / row["filename"]
    if sha(path) != row["source"] or row["holdout"]["kind"] != "passed" or row["kind"] != "passed":
        raise ValueError(f"Invalid reader input {path}")
    return path


def prepare(folder, cell, runtime, calibration):
    """Stage just the source and offline build dependencies, without prior sessions or guides."""
    path = original(cell)
    if path.suffix == ".cs":
        work, feed = author.prepare(folder, "Conventional", 7, package_only=True)
        if cell["arm"] != "csharp":
            shutil.copytree(calibration / ("new-" + cell["arm"]) / "lib", feed / "lib")
            references(work / "Search.csproj")
        image = SDK
        mounts = ["-v", f"{feed}:/feed:ro"]
        extra = files(feed)
        filename = "Search.cs"
    else:
        work = folder / "work"
        work.mkdir(parents=True)
        for name in ("package.json", "package-lock.json", "tsconfig.json"):
            shutil.copy(TS / name, work)
        image = NODE
        mounts = ["-v", f"{runtime}/node/node_modules:/node_modules:ro", "-e", "HOME=/tmp"]
        extra = {}
        filename = "store.ts"
    shutil.copyfile(path, folder / ("initial" + path.suffix))
    shutil.copyfile(path, work / filename)
    request = (READERS / "task.md").read_text().replace("FILE", filename)
    return work, request, image, mounts, {**files(work), **extra}, filename


async def attempt(args, cell, stage=prepare):
    """Freeze the code through the common controller and retain the separate prediction file."""
    args.folder = folder_for(args.root, cell)
    args.stage = 7
    args.arm = cell["arm"]
    args.provider = cell["provider"]
    inputs = stage(args.folder, cell, args.runtime, args.calibration)
    await author.dispatch(args, *inputs)
    answer = inputs[0] / "answer.json"
    if answer.is_file() and not answer.is_symlink() and answer.stat().st_size <= 16384:
        shutil.copyfile(answer, args.folder / "answer.json")


def launch(args, script=HERE / "reader.py"):
    """Persist assignments before dispatch and keep each randomized block isolated."""
    plan = args.root / "assignment.json"
    if plan.exists():
        raise FileExistsError(plan)
    blocks = assignment()
    dump(plan, blocks)
    for index, block in enumerate(blocks):
        workers = []
        for slot, cell in enumerate(block):
            folder = folder_for(args.root, cell)
            folder.parent.mkdir(exist_ok=True)
            with folder.with_suffix(".log").open("w") as log:
                workers.append(subprocess.Popen(
                    [sys.executable, script, args.root, args.runtime, args.calibration,
                     args.binary, "--slot", str(index), str(slot)], stdout=log, stderr=subprocess.STDOUT))
            print(index, folder.name, flush=True)
        statuses = [worker.wait() for worker in workers]
        if any(statuses):
            raise RuntimeError(f"Review reader logs for block {index}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "runtime", "calibration", "binary"):
        parser.add_argument(arg, type=lambda path: Path(path).resolve())
    parser.add_argument("--slot", type=int, nargs=2)
    args = parser.parse_args()
    if args.slot:
        block, slot = args.slot
        asyncio.run(attempt(args, assignment()[block][slot]))
    else:
        launch(args)
