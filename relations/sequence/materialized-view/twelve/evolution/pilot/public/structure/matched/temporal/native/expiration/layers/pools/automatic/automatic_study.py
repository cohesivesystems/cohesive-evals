"""Repeat stage 23 with identical application starters and a new computed-result convention."""
import argparse
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
from pool_study import HERE as BASE, checks, controls, original, replace, starter, study
from qualify_pools import FAULTS

HERE = Path(__file__).resolve().parent


def manifest(args, prepare=False):
    """Validate prior packet bytes and allow only the two assemblies and the guide section to change."""
    parent = BASE / "manifest.json"
    prior = read_json(parent)
    if (prior != read_json(args.previous / "packets/manifest.json") or prior["binary"] != sha(args.binary)
            or prior["model"] != study.author_session.MODEL or prior["image"] != study.SDK
            or prior["tokens"] != study.CALIBRATION.limit or prior["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller drift")
    for path, digest in prior["sealed"].items():
        if sha(BASE / path) != digest:
            raise ValueError(path)
    feeds = {arm: study.files(args.locked / arm / "feed") for arm in prior["feeds"]}
    for arm, before in prior["feeds"].items():
        changed = {k for k in before if before[k] != feeds[arm].get(k)}
        expected = {"lib/Cohesive.dll", "lib/Cohesive.Relations.dll"} if arm == "Cohesive" else set()
        if before.keys() != feeds[arm].keys() or changed != expected:
            raise ValueError(arm)
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Control drift")
    rows = []
    for slot, old in zip(study.schedule(), prior["records"], strict=True):
        name = slot["name"]
        source = starter(args.matched, slot)
        base = args.previous / "packets" / name
        if (any(old[k] != v for k, v in slot.items()) or sha(source) != old["starter"]
                or study.files(base) != old["files"]):
            raise ValueError(name)
        grades = controls(args, slot, source, old["images"])
        if any(old[k] != v for k, v in grades.items()):
            raise ValueError("Changed scorer or qualification")
        target = args.output / "packets" / name
        with TemporaryDirectory() as folder:
            packet = Path(folder) / name
            shutil.copytree(base, packet)
            if slot["arm"] == "Cohesive":
                guide = packet / "work/SDK.md"
                guide.write_text(replace(guide.read_text(), (BASE / "computed.md").read_text(),
                                         (HERE / "computed.md").read_text()))
            if prepare:
                shutil.copytree(packet, target)
            hashes = study.files(target)
            if hashes != study.files(packet):
                raise ValueError(name)
        rows.append(dict(old, files=hashes))
    sealed = ("protocol.md", "automatic_study.py", "computed.md", "sdk.txt", "Cohesive.cs",
              "replay_getters.py", "diagnostic.json", "faults.json", "../pool_study.py",
              "../read_pools.py", "../reading.json", "../protocol.md")
    return dict(prior, records=rows, feeds=feeds, sdk=(HERE / "sdk.txt").read_text().strip(),
                previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with (patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest),
          patch.object(original, "checks", checks), patch.object(original, "starter", starter)):
        original.run(parser.parse_args())
