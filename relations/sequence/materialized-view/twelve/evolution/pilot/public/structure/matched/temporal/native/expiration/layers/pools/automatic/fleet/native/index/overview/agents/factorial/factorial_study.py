"""Run matched stage 24 blocks with two independent placements of the same SDK index."""
import argparse
import asyncio
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import context_study as context
from context_study import checks, original, prior, starter, study
from fleet import qualify17

HERE = Path(__file__).resolve().parent
VARIANTS = ("Conventional", "Plain", "Comment", "Automatic", "Both")
AUTO = ("Automatic", "Both")
COMMENT = ("Comment", "Both")


def groups():
    """Keep the original eight matched blocks and rotate five launch positions."""
    for i, block in enumerate(context.groups()):
        base = {s["arm"]: s for s in block}
        start = i % len(VARIANTS)
        slots = []
        for variant in VARIANTS[start:] + VARIANTS[:start]:
            slot = base["Conventional" if variant == "Conventional" else "Cohesive"]
            name = f"{variant}-{slot['trial']}-{slot['repeat']}"
            slots.append(dict(slot, name=name, variant=variant))
        yield slots


def schedule():
    """Return all forty slots in the sealed order."""
    for block in groups():
        yield from block


def delivery_slot(slot):
    """Translate only the controller's document switch, retaining the unique session name."""
    return dict(slot, variant="Agents" if slot["variant"] in AUTO else slot["variant"])


def manifest(args, prepare=False):
    """Match both prior packet seals and reject any unexpected file or controller changes."""
    parent = prior.baseline.HERE / "manifest.json"
    old = read_json(parent)
    indexed = read_json(prior.HERE / "manifest.json")
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS
            or indexed["previous"] != sha(parent) or context.INDEX.stat().st_size > context.LIMIT):
        raise ValueError("Baseline drift")
    for root, doc in ((prior.baseline.HERE, old), (prior.HERE, indexed)):
        for path, digest in doc["sealed"].items():
            if sha(root / path) != digest:
                raise ValueError(path)
    for arm, files in old["feeds"].items():
        if study.files(args.locked / arm / "feed") != files:
            raise ValueError(arm)
    parents = {r["name"]: r for r in old["records"]}
    comments = {r["name"]: r for r in indexed["records"]}
    rows = []
    for slot in schedule():
        key = f"{slot['arm']}-{slot['trial']}-{slot['repeat']}"
        prev = parents[key]
        base = args.previous / "packets" / key
        target = args.output / "packets" / slot["name"]
        if (study.files(base) != prev["files"] or sha(starter(args.matched, slot)) != prev["starter"]
                or prev["starter"] != prev["files"]["work/Search.cs"]
                or any(prev[k] != v for k, v in slot.items() if k not in ("name", "variant"))):
            raise ValueError(key)
        expected = dict(prev["files"])
        if prepare:
            shutil.copytree(base, target)
        if slot["variant"] in COMMENT:
            expected["work/Search.csproj"] = comments[key]["files"]["work/Search.csproj"]
            if prepare:
                prior.annotate(target / "work/Search.csproj")
        if slot["variant"] in AUTO:
            expected["work/AGENTS.md"] = sha(context.INDEX)
            if prepare:
                shutil.copyfile(context.INDEX, target / "work/AGENTS.md")
        if study.files(target) != expected:
            raise ValueError(slot["name"])
        rows.append(dict(prev, **slot, files=expected))
    sealed = ("factorial_study.py", "protocol.md", "../context_study.py", "../../../index.md",
              "../../../manifest.json", "../../../../manifest.json")
    return dict(old, records=rows, previous=sha(parent), controller=sha(Path(context.CALIBRATION.__file__)),
                sealed={p: sha(HERE / p) for p in sealed})


def validate(args):
    """Require identical local and reproducible manifests."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Factorial packet drift")


def deliveries():
    """Use the existing automatic-source preflight for exactly the two enabled cells."""
    for block in groups():
        yield [delivery_slot(slot) for slot in block]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "probe", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
        else:
            validate(args)
            if args.action in ("probe", "live"):
                blocks = list(deliveries())
                with patch.object(context, "groups", lambda: iter(blocks)):
                    asyncio.run(context.run(args))
            elif args.action == "grade":
                with patch.object(study, "evaluate", qualify17.evaluate):
                    slots = list(schedule())
                    for n in range(0, len(slots), 2):
                        study.grade_pair(args, slots[n:n + 2])
            elif args.action == "export":
                import evidence
                args.archive = args.output / "results"
                evidence.export(args, schedule, starter, original.result, validate)
