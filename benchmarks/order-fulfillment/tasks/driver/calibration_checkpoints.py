"""Reconstruct the two independent budget fixtures on one published SDK, without author solutions."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from isolation import inspect_inputs
from participant import cold_build, files
from sdk_release import upgrade

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "ranked"))
from tooling import prepare as prepare_tools

ARMS = ("conventional", "cohesive", "cohesive-mcp")
STAGES = ("remainder", "ranked")


def apply_patch(work, path):
    """Apply only the archived changes that precede this request, failing on context drift."""
    subprocess.run(["git", "apply", "--no-index", str(path)], cwd=work, check=True)


def checkpoint(stage, arm):
    """Use the same physical database for both native arms, including archive metadata."""
    source = "cohesive" if arm == "cohesive-mcp" else arm
    return ROOT / stage / "evidence" / source


def build_sources(authors, feed, out):
    """Rebuild the archived source pair and pin the ranking SDK before either task starts."""
    initial = json.loads((HERE / "evidence/inputs.json").read_bytes())
    for arm in ("conventional", "cohesive"):
        release = out / "remainder" / arm / "work"
        shutil.copytree(authors / arm, release)
        if files(release) != initial[arm]:
            raise ValueError(f"Unexpected baseline for {arm}")
        patch = (HERE / "evidence/partial-release-01/conventional/submission.patch"
                 if arm == "conventional" else ROOT / "partial-release/host.patch")
        apply_patch(release, patch)
        previous = json.loads((checkpoint("remainder", arm) / "checkpoint.json").read_bytes())
        if files(release) != previous["source"]:
            raise ValueError(f"Release checkpoint mismatch for {arm}")
        if arm == "cohesive":
            upgrade(release, feed, "b38e6b49",
                    "b25b2c5ac8b6f73a89b3e4512f8456d20375fe4332f21af000af6f5c034ad6a3",
                    "2437830b2d8b5af1df2f1b6ddc7085d2fe4ffc6e3d9fa6f6890b09c6c6649f07")
        ranked = out / "ranked" / arm / "work"
        shutil.copytree(release, ranked)
        if arm == "conventional":
            apply_patch(ranked, ROOT / "remainder/evidence/conventional/session/submission.patch")
        apply_patch(ranked, ROOT / "remainder/repairs" / f"{arm}.patch")
        expected = json.loads((checkpoint("ranked", arm) / "checkpoint.json").read_bytes())
        if files(ranked) != expected["source"]:
            raise ValueError(f"Ranking checkpoint mismatch for {arm}")
    for stage in STAGES:
        shutil.copytree(out / stage / "cohesive", out / stage / "cohesive-mcp")


def prepare(authors, template, feed, out):
    """Cold-build and isolate the shells, then bind each packet to the checked source and database."""
    pins = json.loads((HERE / "evidence/budget-02/inputs.json").read_bytes())
    out.mkdir(parents=True, exist_ok=False)
    build_sources(authors, feed, out)
    prepare_tools(out / "remainder/cohesive/work", template, feed, out / "tools")
    for stage in STAGES:
        root = out / stage
        expected = pins["stages"][stage]
        shutil.copyfile(ROOT / stage / "task.md", root / "task.md")
        if hashlib.sha256((root / "task.md").read_bytes()).hexdigest() != expected["packetSha256"]:
            raise ValueError(f"Unexpected task packet for {stage}")
        for arm in ARMS:
            seed = checkpoint(stage, arm)
            destination = root / "evidence" / arm
            destination.mkdir(parents=True)
            shutil.copyfile(seed / "database.dump", destination / "database.dump")
            record = json.loads((seed / "checkpoint.json").read_bytes())
            work = root / arm / "work"
            cold_build(work)
            source = files(work)
            isolation = inspect_inputs(work.parent, "work", source)
            manifest = dict(arm=arm, databaseSha256=record["databaseSha256"], source=source, isolation=isolation)
            pinned = expected["arms"][arm]
            if manifest != {k: pinned[k] for k in manifest}:
                raise ValueError(f"Unmatched calibration checkpoint at {stage}/{arm}")
            if hashlib.sha256((destination / "database.dump").read_bytes()).hexdigest() != pinned["databaseSha256"]:
                raise ValueError(f"Unexpected database at {stage}/{arm}")
            (destination / "checkpoint.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("authors", "template", "feed", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.authors.resolve(), args.template.resolve(), args.feed.resolve(), args.out.resolve())
