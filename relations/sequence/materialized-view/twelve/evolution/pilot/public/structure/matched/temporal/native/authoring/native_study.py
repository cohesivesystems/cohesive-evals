"""Repeat the frozen stage 19 schedule with the qualified native assemblies and SDK guide."""
import argparse
import asyncio
from pathlib import Path
import shutil
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import qualify_native
import time_study as baseline
from time_study import study, checks, qualify17, starter, result

HERE = Path(__file__).resolve().parent


def manifest(args, prepare=False):
    """Allow only qualified dependency replacements and an appended SDK documentation section."""
    parent = baseline.HERE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json")
            or old["binary"] != sha(args.binary) or old["image"] != study.SDK
            or old["model"] != study.author_session.MODEL
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Baseline or controller drift")
    for origin in (parent, baseline.PARENT / "manifest.json", study.HERE / "manifest.json",
                   args.matched / "repair/manifest.json", args.matched / "repair/capacity/manifest.json"):
        for path, digest in read_json(origin)["sealed"].items():
            if sha(origin.parent / path) != digest:
                raise ValueError(path)
    receipt = read_json(qualify_native.HERE / "qualification.json")
    if receipt != qualify_native.evidence(args):
        raise ValueError("Native qualification drift")
    feeds = old["feeds"]
    feeds["Cohesive"].update(receipt["replacements"])
    for arm, expected in feeds.items():
        if study.files(args.locked / arm / "feed") != expected:
            raise ValueError(arm)
    records = []
    for slot, row in zip(study.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        target = args.output / "packets" / name
        if (any(row[k] != v for k, v in slot.items()) or study.files(base) != row["files"]
                or sha(starter(args.matched, slot)) != row["starter"]):
            raise ValueError(name)
        if prepare:
            shutil.copytree(base, target)
        files = row["files"].copy()
        if slot["arm"] == "Cohesive":
            key = "work/SDK.md"
            guide = (base / key).read_bytes() + b"\n" + (HERE / "relationships.md").read_bytes()
            if prepare:
                (target / key).write_bytes(guide)
            if (target / key).read_bytes() != guide:
                raise ValueError(key)
            files[key] = sha(target / key)
        if study.files(target) != files:
            raise ValueError(name)
        ref = receipt["references"][slot["arm"]]
        records.append(dict(row, files=files, reference=ref["source"]))
    sealed = ("native_study.py", "relationships.md", "protocol.md", "../qualification.json", "../qualify_native.py")
    return dict(records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed},
                sdk=receipt["sdk"], feeds=feeds,
                **{k: old[k] for k in ("binary", "image", "tokens", "seconds", "model")})


def validate(args):
    """Require archived and local hashes to match before using any packet or grade."""
    frozen = read_json(HERE / "manifest.json")
    if frozen != read_json(args.output / "packets/manifest.json") or frozen != manifest(args):
        raise ValueError("Native study drift")


def run(args):
    """Reuse the baseline controller, isolated grading and two-phase evidence reconciliation."""
    with checks():
        if args.action == "prepare":
            dump(args.output / "packets/manifest.json", manifest(args, True))
            return
        validate(args)
        if args.action == "live":
            asyncio.run(study.live(args))
        elif args.action == "grade":
            slots = list(study.schedule())
            with patch.object(study, "evaluate", qualify17.evaluate):
                for i in range(0, len(slots), 2):
                    study.grade_pair(args, slots[i:i+2])
        elif args.action == "export":
            import evidence
            args.archive = args.output / "results"
            evidence.export(args, study.schedule, starter, result, validate)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
