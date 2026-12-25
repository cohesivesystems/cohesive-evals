"""Seal source-equivalent inline views and reuse the original stage 22 read-only controller."""
import argparse
import asyncio
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import discovery
from discovery import BASE, controller, files, pointer, read_layers

HERE = Path(__file__).resolve().parent


def schedule(old):
    """Replace only the inspection arm of each randomized triplet."""
    for row in discovery.schedule(old):
        if row["condition"] == "Inspection":
            row = dict(row, name=row["name"].replace("Inspection", "Inline"), condition="Inline")
        yield row


def verify_view(source, view):
    """Require byte recovery by deleting only the two generated comment blocks at AsOf."""
    lines = view.splitlines(keepends=True)
    blocks = []
    for i, line in enumerate(lines):
        if not line.lstrip().startswith(b".AsOf("):
            continue
        start = i
        while start and lines[start - 1].lstrip().startswith(b"// "):
            start -= 1
        blocks.append(b"".join(lines[start:i]))
    if len(blocks) != 2 or not all(blocks):
        raise ValueError("Expected two annotated lookups")
    restored = view
    for block in blocks:
        if restored.count(block) != 1:
            raise ValueError("Ambiguous annotation")
        restored = restored.replace(block, b"", 1)
    if restored != source:
        raise ValueError("Source changed")
    descriptions = [b"".join(line.lstrip()[3:] for line in b.splitlines(keepends=True)) for b in blocks]
    if ((discovery.HERE / "Search.plan.txt").read_bytes() not in descriptions
            or not any(d.startswith(b"DispatchName by ") for d in descriptions)):
        raise ValueError("Wrong lookup description")


def manifest(args, prepare=False):
    """Validate all historical inputs and derive exactly one source-view substitution per block."""
    parent = BASE / "reading.json"
    old = read_json(parent)
    prior = read_json(discovery.HERE / "reading.json")
    root = args.packets.parent
    if (sha(args.binary) != old["binary"] or controller.author_session.MODEL != old["model"]
            or old["answers"] != read_layers.oracle() or controller.SDK != prior["image"]
            or controller.CALIBRATION.limit != prior["tokens"] or controller.author_session.SECONDS != prior["seconds"]
            or sha(root / "Cohesive.Relations.dll") != prior["assembly"]):
        raise ValueError("Controller or SDK drift")
    rows = []
    for slot in schedule(old):
        base = args.previous / slot["parent"]
        target = args.packets / slot["name"]
        if files(base) != slot["files"] or any(p.is_symlink() for p in base.rglob("*")):
            raise ValueError(base)
        expected = dict(slot["files"])
        if prepare:
            shutil.copytree(base, target)
        if slot["condition"] == "Inline":
            build = root / "generated" / f"Cohesive-{slot['trial']}-1"
            for key in ("Search.cs", "Contract.cs"):
                if sha(build / key) != expected["work/" + key]:
                    raise ValueError(key)
            if (sha(build / "Program.cs") != sha(HERE / "Annotate.cs.txt")
                    or sha(build / "bin/Release/net10.0/Cohesive.Relations.dll") != prior["assembly"]):
                raise ValueError(build)
            view = build / "Annotated.txt"
            verify_view((base / "work/Search.cs").read_bytes(), view.read_bytes())
            expected["work/Search.cs"] = sha(view)
            if prepare:
                shutil.copyfile(view, target / "work/Search.cs")
        if files(target) != expected or any(p.is_symlink() for p in target.rglob("*")):
            raise ValueError(target)
        rows.append(dict(slot, files=expected))
    sealed = ("inline_study.py", "protocol.md", "Annotate.cs.txt", "generate.sh", "../inspection/generate.sh",
              "../inspection/discovery.py", "../inspection/reading.json", "../pointer/pointer.py", "../read_layers.py")
    return dict(old, previous=sha(parent), records=rows, sealed={p: sha(HERE / p) for p in sealed},
                **{k: prior[k] for k in ("tokens", "seconds", "image", "sdk", "assembly")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "live", "collect"))
    for key in ("binary", "previous", "packets", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    frozen = HERE / "reading.json"
    if args.action == "prepare":
        dump(frozen, manifest(args, True))
    elif manifest(args) != read_json(frozen):
        raise ValueError("Sealed inputs changed")
    elif args.action == "live":
        asyncio.run(pointer.run(args, read_json(frozen)["records"]))
    else:
        with patch.object(discovery, "HERE", HERE):
            discovery.collect(args)
