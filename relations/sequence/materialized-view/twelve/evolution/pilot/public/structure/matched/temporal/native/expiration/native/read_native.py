"""Run independent stage 21 predictions with the original packets plus the new SDK paragraph."""
import argparse
import asyncio
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import review21
import read_scores
from turn import files

HERE = Path(__file__).resolve().parent


def packet(base, target, prior):
    """Check the archived inputs, then change only the SDK guide in the Cohesive arm."""
    if files(base) != prior["files"]:
        raise ValueError(prior["name"])
    shutil.copytree(base, target)
    if prior["arm"] == "Cohesive":
        guide = target / "work/SDK.md"
        guide.write_bytes(guide.read_bytes() + (HERE / "guide.md").read_bytes())
    return files(target)


def prepare(args):
    """Freeze the same questions, oracle, controller and starter schedule before dispatch."""
    parent = review21.HERE / "reading.json"
    old = read_json(parent)
    if (old["binary"] != sha(args.binary) or old["model"] != review21.author_session.MODEL
            or old["answers"] != review21.oracle() or old["script"] != sha(review21.HERE / "review21.py")):
        raise ValueError("Review drift")
    records = []
    for row in old["records"]:
        name = row["name"]
        hashes = packet(args.previous / name, args.packets / name, row)
        records.append(dict(row, files=hashes))
    return dict(old, records=records, previous=sha(parent), adapter=sha(Path(__file__)))


def collect(root):
    """Give the unchanged scorer a temporary copy of its expected controller and manifest."""
    with TemporaryDirectory() as folder, patch.object(read_scores, "HERE", Path(folder)):
        for source in (review21.HERE / "review21.py", HERE / "reading.json"):
            shutil.copyfile(source, Path(folder) / source.name)
        read_scores.collect(root)
        shutil.copyfile(Path(folder) / "reviews.json", HERE / "reviews.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "previous", "packets", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    dump(HERE / "reading.json", prepare(args))
    asyncio.run(review21.run(args))
    collect(args.output.parent)
