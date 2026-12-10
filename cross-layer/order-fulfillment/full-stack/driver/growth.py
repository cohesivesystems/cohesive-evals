"""Prepare independent growth-budget turns from the pinned cancellation and picking checkpoints."""

import argparse
from pathlib import Path
import shutil

from author_environment import add_tests, smoke
from budget import GROWTH
from calibration import HERE, verify_dependencies
from calibration_checkpoints import ARMS, STAGES, prepare_tools
from cohesive_evals.evidence import dump, read_json, sha
from discovery import check
from isolation import inspect_inputs
from participant import files
from sdk_release import checked, upgrade

ROOT = HERE / "evidence/growth-01"
BASE = HERE / "evidence/budget-02"
GUIDE = ROOT / "COHESIVE-EXAMPLE.md"
SDK = "138e358888c95d322a95c2b4c50429fca1c16102"
MANIFEST = "1590cee931ed65ab7f36823576f80aec804814636eb4a30fb16c62dd7864114b"
TOOLS = "d7ffc5dab23af820ab2e5c0e4a558f81f8a9423ef68aabed4b55f5976f1bd2e6"


def prepare(source, feed, out):
    """Validate the prior sources, upgrade both native arms together and admit each cold workspace."""
    prior = read_json(BASE / "inputs.json")
    image = read_json(HERE / "evidence/environment-01/environment.json")["image"]
    manifest = checked(feed / "dependency-manifest.json", MANIFEST)
    if read_json(manifest)["sourceRevision"] != SDK:
        raise ValueError("Unexpected SDK revision")
    plan = dict(sdk=SDK, manifest=MANIFEST, tools=TOOLS, execServer=prior["execServer"],
                policy=GROWTH.name, limit=GROWTH.limit, wallSeconds=2700, image=image, stages={})
    out.mkdir(parents=True, exist_ok=False)
    for stage in STAGES:
        old = prior["stages"][stage]
        root = out / stage
        root.mkdir()
        shutil.copyfile(checked(source / stage / "task.md", old["packetSha256"]), root / "task.md")
        entry = dict(packetSha256=old["packetSha256"], arms={})
        plan["stages"][stage] = entry
        for arm in ARMS:
            work = root / arm / "work"
            seed = root / "evidence" / arm
            seed.mkdir(parents=True)
            parent = old["arms"][arm]
            digest = parent["databaseSha256"]
            archive = seed / "database.dump"
            shutil.copyfile(checked(source / stage / "evidence" / arm / "database.dump", digest), archive)
            if arm == "cohesive-mcp":
                shutil.copytree(root / "cohesive/work", work)
            else:
                shutil.copytree(source / stage / arm / "work", work, symlinks=True)
                if any(p.is_symlink() for p in work.rglob("*")) or files(work) != parent["source"]:
                    raise ValueError(f"Unexpected parent at {stage}/{arm}")
                if arm == "cohesive":
                    upgrade(work, feed, prior["sdk"][:8], MANIFEST)
                    shutil.copyfile(GUIDE, work / GUIDE.name)
                add_tests(work)
            observed = files(work)
            isolation = inspect_inputs(work.parent, "work", observed, image=image)
            smoke(work, image, archive, digest)
            if arm == "cohesive":
                entry["example"] = check(work, image, GUIDE)
            record = dict(arm=arm, databaseSha256=digest, source=observed, authorImage=image, isolation=isolation)
            dump(seed / "checkpoint.json", record)
            entry["arms"][arm] = record
            print(stage, arm, "ready", flush=True)
        if entry["arms"]["cohesive-mcp"] != dict(entry["arms"]["cohesive"], arm="cohesive-mcp"):
            raise ValueError("Different native inputs")
    verify_dependencies(plan)
    prepare_tools(out / "remainder/cohesive/work", source / "tools/cohesive-mcp", feed, out / "tools",
                  manifest_hash=MANIFEST, tools_hash=TOOLS)
    plan["exporter"] = files(out / "tools/cohesive-mcp/Development")
    plan["server"] = sha(out / "tools/host-only/server/Cohesive.Adapters.Mcp.Development.dll")
    dump(out / "inputs.json", plan)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "feed", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.feed.resolve(), args.out.resolve())
