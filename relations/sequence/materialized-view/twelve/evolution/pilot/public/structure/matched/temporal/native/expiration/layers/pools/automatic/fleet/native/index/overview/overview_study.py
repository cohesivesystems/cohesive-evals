"""Compare a project overview with the original stage 24 packets under the same controller."""
import argparse
import asyncio
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import index_study as prior
from index_study import checks, original, starter, study
from fleet import qualify17

HERE = Path(__file__).resolve().parent


def groups(include_control):
    """Keep the matched starter order and alternate the position of the overview."""
    slots = list(study.schedule())
    for n in range(0, len(slots), 2):
        pair = slots[n:n + 2]
        sdk, = [s for s in pair if s["arm"] == "Cohesive"]
        overview = dict(sdk, name=sdk["name"].replace("Cohesive", "Overview"), variant="Overview")
        if include_control:
            block = [dict(s, variant=s["arm"]) for s in pair]
            block.insert((n // 2) % 3, overview)
        else:
            block = [overview if s == sdk else dict(s, variant=s["arm"]) for s in pair]
        yield block


def schedule(include_control):
    """Flatten the groups for the standard archive exporter."""
    for block in groups(include_control):
        yield from block


def manifest(args, prepare=False):
    """Reject packet drift and require the project overview to be the only added file."""
    parent = prior.HERE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller drift")
    for path, digest in old["sealed"].items():
        if sha(prior.HERE / path) != digest:
            raise ValueError(path)
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
            raise ValueError(arm)
    if not (HERE / "project.md").read_bytes().endswith((prior.HERE / "index.md").read_bytes()):
        raise ValueError("Capability entries changed")
    parents = {row["name"]: row for row in old["records"]}
    records = []
    for slot in schedule(args.control):
        key = slot["name"].replace("Overview", "Cohesive")
        prev = parents[key]
        base = args.previous / "packets" / key
        source = starter(args.matched, slot)
        if (any(prev[k] != v for k, v in slot.items() if k not in ("name", "variant"))
                or study.files(base) != prev["files"] or sha(source) != prev["starter"]
                or prev["starter"] != prev["files"]["work/Search.cs"]):
            raise ValueError(key)
        target = args.output / "packets" / slot["name"]
        expected = dict(prev["files"])
        if prepare:
            shutil.copytree(base, target)
        if slot["variant"] == "Overview":
            expected["work/README.md"] = sha(HERE / "project.md")
            if prepare:
                shutil.copyfile(HERE / "project.md", target / "work/README.md")
        if study.files(target) != expected:
            raise ValueError(slot["name"])
        records.append(dict(prev, **slot, files=expected))
    sealed = ("overview_study.py", "project.md", "protocol.md", "../manifest.json", "../index.md")
    return dict(old, records=records, previous=sha(parent), control=args.control,
                sealed={k: sha(HERE / k) for k in sealed})


def validate(args):
    """Require identical committed, working and freshly computed packet receipts."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Overview packet drift")


async def live(args):
    """Launch only complete matched blocks, using the original two-turn author sessions."""
    (args.output / "live").mkdir()
    for block in groups(args.control):
        results = await asyncio.gather(*(study.attempt(args, slot) for slot in block), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result


def grade(args):
    """Grade every sealed checkpoint once using the original paired fixture runner."""
    with patch.object(study, "evaluate", qualify17.evaluate):
        slots = list(schedule(args.control))
        for n in range(0, len(slots), 2):
            study.grade_pair(args, slots[n:n + 2])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    parser.add_argument("--control", action="store_true", help="Include a fresh project-comment-only arm")
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
        else:
            validate(args)
            if args.action == "live":
                asyncio.run(live(args))
            elif args.action == "grade":
                grade(args)
            elif args.action == "export":
                import evidence
                args.archive = args.output / "results"
                evidence.export(args, lambda: schedule(args.control), starter, original.result, validate)
