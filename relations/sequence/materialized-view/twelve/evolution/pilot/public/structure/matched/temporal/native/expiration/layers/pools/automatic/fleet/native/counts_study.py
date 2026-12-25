"""Seal and run the stage 24 repeat, preserving all starter and prompt bytes."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import fleet_study as prior
from fleet_study import original, study, starter
from qualify_fleet_counts import FAULTS, HERE, checks, reference


def manifest(args, prepare=False):
    """Allow only the SDK, XML and guide changes, verifying the original controls and driver."""
    parent = prior.HERE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for path, digest in old["sealed"].items():
        if sha(prior.HERE / path) != digest:
            raise ValueError(path)
    feeds = {arm: study.files(args.locked / arm / "feed") for arm in old["feeds"]}
    for arm, before in old["feeds"].items():
        changed = {k for k in before if before[k] != feeds[arm].get(k)}
        expected = {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml"} if arm == "Cohesive" else set()
        if before.keys() != feeds[arm].keys() or changed != expected:
            raise ValueError(arm)
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Changed controls")
    records = []
    for slot, prev in zip(study.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        source = starter(args.matched, slot)
        if (any(prev[k] != v for k, v in slot.items()) or study.files(base) != prev["files"]
                or sha(source) != prev["starter"] or prev["starter"] != prev["files"]["work/Search.cs"]):
            raise ValueError(name)
        with patch.object(prior, "reference", reference):
            grades = prior.controls(args, slot, source, prev["images"])
        if grades["scorer"] != prev["scorer"]:
            raise ValueError("Changed grader")
        target = args.output / "packets" / name
        with TemporaryDirectory() as folder:
            packet = Path(folder) / name
            shutil.copytree(base, packet)
            if slot["arm"] == "Cohesive":
                guide = packet / "work/SDK.md"
                guide.write_text(guide.read_text() + (HERE / "guide.md").read_text())
            if prepare:
                shutil.copytree(packet, target)
            hashes = study.files(target)
            if hashes != study.files(packet):
                raise ValueError(name)
        records.append(dict(prev, files=hashes, **grades))
    sealed = ("counts_study.py", "qualify_fleet_counts.py", "protocol.md", "Fleet.cs.txt",
              "faults.json", "guide.md", "sdk.txt", "../manifest.json", "../fleet_study.py")
    return dict(old, records=records, previous=sha(parent), feeds=feeds, sdk=(HERE / "sdk.txt").read_text().strip(),
                sealed={k: sha(HERE / k) for k in sealed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
