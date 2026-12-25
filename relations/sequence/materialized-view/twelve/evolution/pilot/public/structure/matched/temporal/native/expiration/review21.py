"""Run isolated comprehension probes on the accepted first repeat applications."""
import argparse
import asyncio
import json
from pathlib import Path
import shutil
from types import SimpleNamespace
from cohesive_evals.evidence import dump, read_json, sha
from turn import files
import author_session

def schedule():
    """Replay the frozen order."""
    for row in read_json(OLD / "manifest.json")["records"]:
        yield {k: row[k] for k in ("arm", "trial", "repeat", "name")}

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "second"


def starter(matched, slot):
    """Require passing, reopened stage 20 sources for both arms."""
    name = f"{slot['arm']}-{slot['trial']}-1"
    path = OLD / "results" / (name + "-final.cs")
    row, = [r for r in read_json(OLD / "results/results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if grade["kind"] != "passed" or not grade["reopened"] or grade["passed"] != 71 or grade["source"] != sha(path):
        raise ValueError(name)
    return path


def oracle():
    """Independently enumerate predecessors and current or proposed correction windows."""
    text = (HERE / "questions.md").read_text()
    versions = [line.split() for line in text.split("expiry) are\n")[1].split("The current")[0].splitlines()]
    probes = [line.split() for line in text.split("in order, are\n")[1].split("All loads")[0].splitlines()]
    result = {}
    for proposed in (False, True):
        names = []
        owners = [set() for _ in range(10)]
        for root, unit, market, stamp in probes:
            at = -1 if stamp == "null" else int(stamp)
            rows = [(int(t), n.strip('"'), int(end) if end != "null" else None)
                    for u, m, t, n, end in versions if (u, m) == (unit, market) and int(t) <= at]
            fallback = "Live" if unit == "e" else None
            start, name, end = max(rows, default=(-1, fallback, None))
            names.append(fallback if proposed and end is not None and at >= end else name)
            west = unit == "e" and market == "W"
            middle = west and 20 <= at < 40
            east = unit == "e" and market == "E"
            flags = [middle and (not proposed or at < 30), middle and (not proposed or at < 35),
                     middle, west and 25 <= at < 40, middle or (east and at >= 22),
                     west and at >= 40 and (not proposed or at < 50), unit == "e",
                     unit == "g" and at >= 20, east and at >= 20 and (not proposed or at < 26), False]
            for matches, include in zip(owners, flags, strict=True):
                if include:
                    matches.add(root)
        result["future" if proposed else "names"] = names
        result["refresh" if proposed else "owners"] = ["".join(sorted(s)) for s in owners]
    return result


def prepare(args):
    """Expose only the original source, contract and existing stack documentation."""
    rows = []
    parent = read_json(OLD / "manifest.json")
    if sha(args.binary) != parent["binary"] or author_session.MODEL != parent["model"]:
        raise ValueError("Controller drift")
    for slot, old in zip(schedule(), parent["records"], strict=True):
        name = slot["name"]
        work = args.packets / name / "work"
        work.mkdir(parents=True)
        for key in ("Contract.cs", "SDK.md"):
            path = args.previous / "packets" / name / "work" / key
            if path.exists():
                if sha(path) != old["files"]["work/" + key]:
                    raise ValueError(key)
                shutil.copyfile(path, work / key)
        shutil.copyfile(starter(None, slot), work / "Search.cs")
        (work.parent / "prompt.md").write_text((HERE / "questions.md").read_text() + "\n" + (HERE / "requirement.md").read_text())
        rows.append(dict(slot, files=files(work.parent)))
    return dict(records=rows, answers=oracle(), binary=parent["binary"], model=parent["model"],
                previous=sha(OLD / "manifest.json"), script=sha(Path(__file__)))


async def run(args):
    """Dispatch four at a time after sealing independent answers and inputs."""
    import run_review
    slots = list(schedule())
    args.output.mkdir()
    for i in range(0, len(slots), 4):
        await asyncio.gather(*(run_review.review(s, args) for s in slots[i:i+4]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "previous", "packets", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    dump(HERE / "reading.json", prepare(args))
    asyncio.run(run(args))
