"""Seal and run stage 22 read-only predictions independently of implementation."""
import argparse
import asyncio
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import review21
import read_scores
from turn import files

HERE = Path(__file__).resolve().parent


def oracle():
    """Enumerate expected names and owners independently of either implementation."""
    current = ["Live", "Pair", "Live", "Live", "Live", "Live", "Live", "",
               None, None, "Live", "Live", "Live", None, None, "Live", "Live", None]
    future = ["Early", "Pair", "Unit", "West", "Live", "Late", "Live", "",
              "Ghost", "West", "East", "Unit", "Live", "East", None, "Unit", "East", "Ghost"]
    catalog = "ABCDEFGHKLMP"
    return dict(names=current, future=future,
                owners=["B", "", "", "", "", "", "", catalog, "", "H"],
                refresh=["B", "BCLP", "BCDEKLP", "DEKLP", "ABCDIJP", "ABCDEFGIJOP",
                         "HKNP", catalog, "IQ", "H"])


def prepare(args):
    """Copy only accepted code, current contract, guide and hypothetical questions."""
    parent = HERE.parent / "native/manifest.json"
    old = read_json(parent)
    if old["binary"] != sha(args.binary) or old["model"] != review21.author_session.MODEL:
        raise ValueError("Controller drift")
    records = []
    for slot, prior in zip(review21.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / name
        if prior["name"] != name or files(base) != prior["files"]:
            raise ValueError(name)
        target = args.packets / name
        work = target / "work"
        work.mkdir(parents=True)
        for key in ("Contract.cs", "SDK.md"):
            if (base / "work" / key).exists():
                shutil.copyfile(base / "work" / key, work / key)
        shutil.copyfile(HERE.parent / f"native/results/{slot['arm']}-{slot['trial']}-1-final.cs", work / "Search.cs")
        (target / "prompt.md").write_text((HERE / "questions.md").read_text() + "\n" +
                                          (HERE / "requirement.md").read_text())
        records.append(dict(slot, files=files(target)))
    return dict(records=records, answers=oracle(), binary=old["binary"], model=old["model"],
                previous=sha(parent), script=sha(review21.HERE / "review21.py"), adapter=sha(Path(__file__)))


def collect(root):
    """Use the same exact-value and impact scoring with this stage's independent oracle."""
    from tempfile import TemporaryDirectory
    with TemporaryDirectory() as folder, patch.object(read_scores, "HERE", Path(folder)), patch.object(read_scores, "oracle", oracle):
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
