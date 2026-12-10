"""Prepare independent growth-budget turns from the pinned cancellation and picking checkpoints."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import shutil
import hashlib

from author_database import carried_database
from author_environment import TESTS, TEMPLATE, add_tests, smoke
from budget import GROWTH, uncached
from calibration import HERE, followup, verify_dependencies
from calibration_checkpoints import ARMS, STAGES, apply_patch, prepare_tools
from cohesive_evals.evidence import dump, read_json, sha
from discovery import check
from grade import get
from grade_release import compiled_host, serve
from isolation import inspect_inputs
from participant import files
from sdk_release import checked, upgrade

ROOT = HERE / "evidence/growth-01"
BASE = HERE / "evidence/budget-02"


@dataclass(frozen=True)
class Trial:
    """Immutable SDK and task selection for a growth rehearsal."""

    root: Path
    sdk: str
    manifest: str
    tools: str
    stages: tuple[str, ...] = STAGES
    exporter_patch: Path | None = None


ORIGINAL = Trial(ROOT, "138e358888c95d322a95c2b4c50429fca1c16102",
                 "1590cee931ed65ab7f36823576f80aec804814636eb4a30fb16c62dd7864114b",
                 "d7ffc5dab23af820ab2e5c0e4a558f81f8a9423ef68aabed4b55f5976f1bd2e6")
REPEAT = Trial(ROOT.with_name("growth-02"), "d819b591851589ed39690b035981e9df55c00b48",
               "4cdea771a0d9906bcc05db2a193431b3865b0410e6f074569a690f16919dd923",
               "cdbcb682d130ab221432d15f06dd5bafa5d3486d5b25474d49ae633fa5272bc6",
               ("remainder",), ROOT.with_name("growth-02") / "export.patch")


def example(trial):
    """Use the same admitted example, changing only its two package version pins."""
    return (ROOT / "COHESIVE-EXAMPLE.md").read_text().replace(ORIGINAL.sdk[:8], trial.sdk[:8])


def prepare(source, feed, out, trial=ORIGINAL):
    """Validate the prior sources, upgrade both native arms together and admit each cold workspace."""
    prior = read_json(BASE / "inputs.json")
    image = read_json(HERE / "evidence/environment-01/environment.json")["image"]
    manifest = checked(feed / "dependency-manifest.json", trial.manifest)
    if read_json(manifest)["sourceRevision"] != trial.sdk:
        raise ValueError("Unexpected SDK revision")
    plan = dict(sdk=trial.sdk, manifest=trial.manifest, tools=trial.tools, execServer=prior["execServer"],
                policy=GROWTH.name, limit=GROWTH.limit, wallSeconds=2700, image=image, stages={})
    out.mkdir(parents=True, exist_ok=False)
    for stage in trial.stages:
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
                    upgrade(work, feed, prior["sdk"][:8], trial.manifest)
                    (work / "COHESIVE-EXAMPLE.md").write_text(example(trial))
                add_tests(work)
            observed = files(work)
            isolation = inspect_inputs(work.parent, "work", observed, image=image)
            smoke(work, image, archive, digest)
            if arm == "cohesive":
                entry["example"] = check(work, image, work / "COHESIVE-EXAMPLE.md")
            record = dict(arm=arm, databaseSha256=digest, source=observed, authorImage=image, isolation=isolation)
            dump(seed / "checkpoint.json", record)
            entry["arms"][arm] = record
            print(stage, arm, "ready", flush=True)
        if entry["arms"]["cohesive-mcp"] != dict(entry["arms"]["cohesive"], arm="cohesive-mcp"):
            raise ValueError("Different native inputs")
    verify_dependencies(plan, trial.stages)
    prepare_tools(out / "remainder/cohesive/work", source / "tools/cohesive-mcp", feed, out / "tools",
                  manifest_hash=trial.manifest, tools_hash=trial.tools)
    if trial.exporter_patch:
        apply_patch(out / "tools/cohesive-mcp", trial.exporter_patch)
    plan["exporter"] = files(out / "tools/cohesive-mcp/Development")
    plan["server"] = sha(out / "tools/host-only/server/Cohesive.Adapters.Mcp.Development.dll")
    dump(out / "inputs.json", plan)


def verify_starts(ready, trial=ORIGINAL):
    """Compare HTTP state on fresh restores with the independently saved starting observations."""
    for stage in trial.stages:
        for arm in ("conventional", "cohesive"):
            root = ready / stage
            seed = root / "evidence" / arm
            digest = read_json(seed / "checkpoint.json")["databaseSha256"]
            with compiled_host(root / arm / "work") as (host, build):
                build.check_returncode()
                with carried_database(host, seed / "database.dump", digest), serve(host):
                    observed = dict(shipping=list(get(host, "/orders/legacy/shipping")),
                                    available=get(host, "/inventory/widget")[1]["available"],
                                    balance=list(get(host, "/orders/legacy/reservation-balance")),
                                    page=list(get(host, "/locations/A/pick-list")))
                    if observed != read_json(ROOT / f"{stage}-{arm}-start.json"):
                        raise ValueError(f"Unexpected starting behavior at {stage}/{arm}")


def report(trial=ORIGINAL):
    """Recompute both meters and validate the SDK, example and reference fixture for every arm."""
    pins = read_json(trial.root / "inputs.json")
    previous = read_json(BASE / "inputs.json")
    if (pins["sdk"], pins["manifest"], pins["tools"]) != (trial.sdk, trial.manifest, trial.tools):
        raise ValueError("Unexpected SDK or host tools")
    if pins["execServer"] != previous["execServer"]:
        raise ValueError("Unexpected execution server")
    if pins["image"] != read_json(HERE / "evidence/environment-01/environment.json")["image"]:
        raise ValueError("Different author environment")
    for stage, entry in pins["stages"].items():
        if entry["example"] != "Offline checks passed.":
            raise ValueError(f"Unverified guide at {stage}")
        for arm, seed in entry["arms"].items():
            guide = None if arm == "conventional" else hashlib.sha256(example(trial).encode()).hexdigest()
            if seed["authorImage"] != pins["image"] or seed["source"].get("COHESIVE-EXAMPLE.md") != guide:
                raise ValueError(f"Image or guide drift at {stage}/{arm}")
            for name in ("Fulfillment.Tests.csproj", "Program.cs", "README.md"):
                if seed["source"][str(TESTS / name)] != sha(TEMPLATE / name):
                    raise ValueError(f"Different test starter at {stage}/{arm}")
            if arm != "cohesive-mcp":
                expected = previous["stages"][stage]["arms"][arm]["observed"]
                if read_json(ROOT / f"{stage}-{arm}-start.json") != expected:
                    raise ValueError(f"Starting observation drift at {stage}/{arm}")
    result = followup(trial.root, policy=GROWTH, guidance=BASE, stages=trial.stages)
    for row in result["sessions"]:
        row["uncachedPlusOutput"] = uncached(row["usage"])
        if row["task"] == "remainder":
            folder = trial.root / row["task"] / row["arm"]
            row["eligibilityChecks"] = len(read_json(folder / "eligibility.json")["checks"])
            row["rollback"] = read_json(folder / "rollback.json")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", action="store_true", help="Use the cancellation-only discovery trial")
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("prepare")
    for name in ("source", "feed", "out"):
        build.add_argument(name, type=Path)
    commands.add_parser("report").add_argument("output", type=Path)
    args = parser.parse_args()
    trial = REPEAT if args.repeat else ORIGINAL
    if args.action == "prepare":
        prepare(args.source.resolve(), args.feed.resolve(), args.out.resolve(), trial)
        verify_starts(args.out.resolve(), trial)
    else:
        dump(args.output, report(trial))
