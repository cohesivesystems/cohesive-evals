"""Replay the frozen #351 cutover submissions serially without dispatching authors."""
import argparse
import csv
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from grade_incremental import HERE, TASKS, digest, read_json, sha
from warehouse_replay import apply

CAMPAIGN = TASKS.parent / "campaigns/warehouse-capture-351"


def replay(root, output, row):
    """Validate both handoff and submitted patch before building a disposable application copy."""
    arm = row["arm"]
    label = f"{row['trial']}-search-cutover-{arm}"
    parent = root / "stages" / "search-cutover" / arm / "evidence" / arm
    tree = root / "trees" / "search-cutover" / arm / "work"
    patch = root / "frozen" / label / "submission.patch"
    pins = read_json(CAMPAIGN / "pins.json")["inputs"][f"search-cutover/{arm}"]
    if digest(tree) != pins["source"] or sha(parent / "database.dump") != pins["database"]:
        raise ValueError(f"Unexpected parent for {label}")
    if sha(patch) != row["patchSha256"]:
        raise ValueError(f"Unexpected patch for {label}")
    result = output / f"{label}.json"
    if result.exists():
        raise FileExistsError(result)
    with tempfile.TemporaryDirectory(dir=output) as temp:
        work = Path(temp) / "work"
        shutil.copytree(tree, work)
        apply(work, patch)
        subprocess.run([sys.executable, HERE / "grade_incremental.py", arm, work, parent, result], check=True)


def main():
    """Keep each published trial number and isolate legacy task imports in fresh interpreters."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trials", type=int, nargs="+", choices=range(1, 6), default=range(1, 6))
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    with (CAMPAIGN / "results.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["task"] == "search-cutover" and int(row["trial"]) in args.trials:
                print(row["trial"], row["arm"], flush=True)
                replay(args.campaign.resolve(), args.output.resolve(), row)


if __name__ == "__main__":
    main()
