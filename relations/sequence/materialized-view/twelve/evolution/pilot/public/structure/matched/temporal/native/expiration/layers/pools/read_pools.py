"""Seal separate read-only predictions and grade exact observations and impact sets."""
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


def oracle():
    """List expected observations independently from application or SDK execution."""
    return dict(
        names=["", "Unit", "West", "West", "Live", "Live", None, "Live", None, "Live", "West"],
        pools=["Red", "Red", "Red", "red", None, "", "Red", "Red", "Red", None, "red"],
        summaries=[
            [["Red", 3, 2, 3, 0], ["red", 1, 1, 1, 0]],
            [["", 1, 1, 1, 0], ["Red", 1, 1, 0, 1], [None, 1, 1, 1, 0]],
            [["Red", 2, 2, 1, 1]],
            [["red", 1, 1, 1, 0], [None, 1, 1, 1, 0]],
            []],
        owners=["", "", "", "", "", "A", "A", "AD", "ABCD", ""],
        refresh=["AC", "ABC", "B", "AD", "ABC", "A", "A", "AD", "ABCD", "B"],
        changed=["AC", "B", "", "AD", "ABC", "A", "A", "", "", "B"])


def score(answer):
    """Score each full array entry including JSON types, and separate refresh from change."""
    key = oracle()
    if not isinstance(answer, dict) or answer.keys() != key.keys():
        return dict(kind="malformed")
    totals = {}
    for field, expected in key.items():
        values = answer[field]
        if not isinstance(values, list) or len(values) != len(expected):
            return dict(kind="malformed")
        if field == "summaries":
            if any(not isinstance(groups, list) or any(
                    not isinstance(g, list) or len(g) != 5 or
                    (g[0] is not None and not isinstance(g[0], str)) or
                    any(type(n) is not int for n in g[1:]) for g in groups) for groups in values):
                return dict(kind="malformed")
        elif any(not isinstance(v, str) and not (v is None and field in ("names", "pools")) for v in values):
            return dict(kind="malformed")
        totals[field] = sum(a == b for a, b in zip(values, expected, strict=True))
    return dict(kind="graded", **totals)


def prepare(args, create=False):
    """Use the same verified stage 22 parent as the paired implementation session."""
    parent = HERE.parent / "manifest.json"
    old = read_json(parent)
    if old["binary"] != sha(args.binary) or old["model"] != review21.author_session.MODEL:
        raise ValueError("Controller drift")
    records = []
    for slot, prior in zip(review21.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        if name != prior["name"] or files(base) != prior["files"]:
            raise ValueError(name)
        target = args.packets / name
        final = HERE.parent / "results" / f"{slot['arm']}-{slot['trial']}-1-final.cs"
        with TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            work.mkdir()
            for key in ("Contract.cs", "SDK.md"):
                path = base / "work" / key
                if path.exists():
                    shutil.copyfile(path, work / key)
            shutil.copyfile(final, work / "Search.cs")
            prompt = (HERE / "questions.md").read_text() + "\n" + (HERE / "requirement.md").read_text()
            (work.parent / "prompt.md").write_text(prompt)
            if create:
                shutil.copytree(folder, target)
            if files(target) != files(Path(folder)):
                raise ValueError(name)
        records.append(dict(slot, files=files(target)))
    return dict(records=records, answers=oracle(), binary=old["binary"], model=old["model"],
                previous=sha(parent), script=sha(review21.HERE / "review21.py"), adapter=sha(Path(__file__)))


def collect(root):
    """Reconcile original controller usage and retain only structured predictions."""
    with TemporaryDirectory() as folder, patch.object(read_scores, "HERE", Path(folder)), \
            patch.object(read_scores, "oracle", oracle), patch.object(read_scores, "score", score):
        for source in (review21.HERE / "review21.py", HERE / "reading.json"):
            shutil.copyfile(source, Path(folder) / source.name)
        read_scores.collect(root)
        shutil.copyfile(Path(folder) / "reviews.json", HERE / "reviews.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "collect"))
    for key in ("binary", "previous", "packets", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    sealed = HERE / "reading.json"
    if args.action == "prepare":
        dump(sealed, prepare(args, True))
    elif prepare(args) != read_json(sealed):
        raise ValueError("Review packet changed")
    elif args.action == "live":
        asyncio.run(review21.run(args))
    elif args.action == "collect":
        collect(args.output.parent)
