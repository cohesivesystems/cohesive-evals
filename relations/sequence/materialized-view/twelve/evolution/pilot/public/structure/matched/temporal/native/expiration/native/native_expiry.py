"""Repeat the frozen stage 21 study with only the revised SDK feed and guide."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from cohesive_evals.evidence import read_json, sha
import expiry_study as original
from expiry import HERE as BASE, checks, starter
from expiry_study import study
from qualify_native import FAULTS, HERE
from read_native import packet

CHANGES = {"lib/Cohesive.Relations.dll", "lib/Cohesive.Relations.xml", "lib/Cohesive.Adapters.Postgres.dll"}


def manifest(args, prepare=False):
    """Reject drift in controller, archived packets, driver, old checks or unrelated libraries."""
    parent = BASE / "manifest.json"
    old = read_json(parent)
    if (old != read_json(args.previous / "packets/manifest.json") or old["binary"] != sha(args.binary)
            or old["model"] != study.author_session.MODEL or old["image"] != study.SDK
            or old["tokens"] != study.CALIBRATION.limit or old["seconds"] != study.author_session.SECONDS):
        raise ValueError("Controller changed")
    for path, digest in old["sealed"].items():
        if sha(BASE / path) != digest:
            raise ValueError(path)
    feeds = {}
    for arm, feed in old["feeds"].items():
        current = study.files(args.locked / arm / "feed")
        changed = {k for k in feed if feed[k] != current.get(k)}
        if current.keys() != feed.keys() or changed != (CHANGES if arm == "Cohesive" else set()):
            raise ValueError(arm)
        feeds[arm] = current
    faults = read_json(args.output / "faults.json")
    if (faults != read_json(HERE / "faults.json")
            or [(f["name"], f["arm"], f["failed"]) for f in faults] != [f[:3] for f in FAULTS]):
        raise ValueError("Negative controls changed")
    records = []
    for slot, prior in zip(study.schedule(), old["records"], strict=True):
        name = slot["name"]
        base = args.previous / "packets" / name
        target = args.output / "packets" / name
        source = starter(args.matched, slot)
        with patch.object(original, "HERE", HERE):
            grades = original.controls(args, slot, source, prior["images"])
        if (any(prior[k] != v for k, v in slot.items()) or prior["starter"] != sha(source)
                or grades["scorer"] != prior["scorer"]):
            raise ValueError(name)
        with TemporaryDirectory() as folder:
            hashes = packet(base, target if prepare else Path(folder) / name, prior)
            if hashes != study.files(target):
                raise ValueError(name)
        records.append(dict(prior, files=hashes, **grades))
    sealed = ("native_expiry.py", "read_native.py", "qualify_native.py", "faults.json", "guide.md",
              "sdk.txt", "Cohesive.cs", "Conventional.cs", "../protocol.md", "../replay_expiry.py")
    return dict(old, records=records, previous=sha(parent), sealed={k: sha(HERE / k) for k in sealed},
                sdk=(HERE / "sdk.txt").read_text().strip(), feeds=feeds)


def validate(args):
    """Reconstruct both manifest copies before grading or diagnostic replay."""
    with patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest):
        original.validate(args)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "validate", "live", "grade", "export"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    with patch.object(original, "HERE", HERE), patch.object(original, "manifest", manifest):
        original.run(parser.parse_args())
