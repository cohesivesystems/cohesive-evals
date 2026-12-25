"""Repeat stage 22 without prompt changes, varying only available SDK documentation."""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import pointer
from pointer import BASE, controller, files, read_layers

HERE = Path(__file__).resolve().parent


def schedule(old):
    """Use the same randomized triplets as the pointer study with a new treatment."""
    for row in pointer.schedule(old):
        if row["condition"] == "Pointed":
            row = dict(row, name=row["name"].replace("Pointed", "Inspection"), condition="Inspection")
        yield row


def manifest(args, prepare=False):
    """Reconcile compiled programs, original input hashes, guide changes and controller."""
    parent = BASE / "reading.json"
    old = read_json(parent)
    settings = read_json(BASE / "manifest.json")
    if (sha(args.binary) != old["binary"] or controller.author_session.MODEL != old["model"]
            or old["answers"] != read_layers.oracle() or controller.SDK != settings["image"]
            or controller.CALIBRATION.limit != settings["tokens"] or controller.author_session.SECONDS != settings["seconds"]):
        raise ValueError("Controller drift")
    root = args.packets.parent
    rows = []
    for slot in schedule(old):
        base = args.previous / slot["parent"]
        target = args.packets / slot["name"]
        if files(base) != slot["files"] or any(p.is_symlink() for p in base.rglob("*")):
            raise ValueError(base)
        expected = dict(slot["files"])
        if prepare:
            shutil.copytree(base, target)
        if slot["condition"] == "Inspection":
            build = root / "generated" / f"Cohesive-{slot['trial']}-1"
            for key in ("Search.cs", "Contract.cs"):
                if sha(build / key) != expected["work/" + key]:
                    raise ValueError(key)
            if (sha(build / "Search.plan.txt") != sha(HERE / "Search.plan.txt")
                    or sha(build / "Program.cs") != sha(HERE / "Inspect.cs.txt")):
                raise ValueError(build)
            guide = (HERE / "guide.md").read_bytes() + b"\n" + (base / "work/SDK.md").read_bytes()
            expected["work/SDK.md"] = sha256(guide).hexdigest()
            expected["work/Search.plan.txt"] = sha(build / "Search.plan.txt")
            if prepare:
                (target / "work/SDK.md").write_bytes(guide)
                shutil.copyfile(build / "Search.plan.txt", target / "work/Search.plan.txt")
        if files(target) != expected or any(p.is_symlink() for p in target.rglob("*")):
            raise ValueError(target)
        rows.append(dict(slot, files=expected))
    sealed = ("discovery.py", "protocol.md", "Inspect.cs.txt", "generate.sh", "sdk.txt", "guide.md",
              "Search.plan.txt", "../pointer/pointer.py", "../read_layers.py")
    return dict(old, previous=sha(parent), records=rows, sdk=(HERE / "sdk.txt").read_text().strip(),
                assembly=sha(root / "feed/lib/Cohesive.Relations.dll"),
                sealed={p: sha(HERE / p) for p in sealed},
                **{k: settings[k] for k in ("tokens", "seconds", "image")})


def exposure(folder):
    """Detect rule excerpts in local command results, stripping grep and cat line numbers."""
    chunks = []
    for line in (folder / "events.jsonl").read_text().splitlines():
        event = json.loads(line)
        item = event["params"].get("item", {})
        if event["method"] == "item/completed" and item.get("type") == "commandExecution":
            for part in (item.get("aggregatedOutput") or "").splitlines():
                chunks.append(re.sub(r"^\s*(?:\S+\.md[:-])?\d+[-:\s]+", "", part))
    text = " ".join(" ".join(chunks).split())
    return dict(original="the SDK refreshes the union of their windows" in text,
                guide="the union of the old and new validity windows. The later expiration" in text,
                plan="restrict refresh to the union of the old and new validity windows" in text)


def collect(args):
    """Regrade with the unchanged stage 22 scorer and save only aggregate retrieval flags."""
    with patch.object(pointer, "HERE", HERE), patch.object(pointer, "exposure", exposure):
        pointer.collect(args)
    path = HERE / "reviews.json"
    results = read_json(path)
    for row in results["runs"]:
        row["retrieved"] = row["exposed"]
        row["exposed"] = any(row["retrieved"].values())
    dump(path, results)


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
        collect(args)
