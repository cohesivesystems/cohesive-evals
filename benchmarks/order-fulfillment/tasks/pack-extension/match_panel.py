"""Compare bounded query SDK builds to the historical Cohesive slots without relaunching baseline authors."""

import asyncio
import csv
import json
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import panel
from sdk_release import upgrade

from cohesive_evals.evidence import dump, read_json, sha

VARIANT = os.environ.get("PACK_SDK", "match")
RUN, CAMPAIGN, REVISION = {
    "match": ("match-961", "pack-extension-02", "0c4efa508575147a028247aa02a975127f32a05a"),
    "guarded": ("guard-964", "pack-extension-03", "7f516b1b848332b164152c00103531afaa4b11f2"),
}[VARIANT]
ROOT = panel.PRIVATE / RUN
DEST = panel.HERE.parents[1] / "campaigns" / CAMPAIGN
BASE = read_json(panel.HERE / "freeze.json")
CONTROL = BASE["arms"]["cohesive"]
ROWS = [r for r in BASE["schedule"] if r["arm"] == "cohesive"]
WORK = ROOT / "cohesive/starter"
CLI = ROOT / "tools/Cohesive.Sdk.Cli"
MANIFEST = sha(DEST / "dependency-manifest.json")
if read_json(DEST / "dependency-manifest.json")["sourceRevision"] != REVISION:
    raise ValueError("Wrong SDK release")


def stage(cli):
    """Upgrade a pristine copy using the verified private release and offline project locks."""
    source = panel.ROOT / "cohesive"
    if panel.t.digest(source / "starter") != CONTROL["control"]["starter"]:
        raise ValueError("Historical starter changed")
    shutil.copytree(source / "starter", WORK)
    for name in ("database.dump", "checkpoint.json"):
        shutil.copyfile(source / name, WORK.parent / name)
    shutil.copytree(cli, CLI)
    feed = ROOT / "release/packages"
    shutil.copyfile(feed.parent / "dependency-manifest.json", feed / "dependency-manifest.json")
    upgrade(WORK, feed, "689adb2b", MANIFEST, include_tests=True)
    shutil.copyfile(WORK / "src/Fulfillment.Application/packages.lock.json", WORK / "packages.lock.json")


def pins():
    """Verify parity on everything except SDK packages, tool files, project versions and locks."""
    old = panel.ROOT / "cohesive/starter"
    for name in set(panel.t.files(old)) | set(panel.t.files(WORK)):
        if name.startswith("packages/Cohesive.") or Path(name).name == "packages.lock.json":
            continue
        original = (old / name).read_bytes()
        if name.endswith(".csproj"):
            original = original.replace(b"689adb2b", REVISION[:8].encode())
        if original != (WORK / name).read_bytes():
            raise ValueError(name)
    actual = [subprocess.check_output(["codex", "--version"], text=True).strip(), panel.t.codex.MODEL]
    if (
        actual != BASE["controller"]
        or sha(panel.BINARY) != BASE["binary"]
        or panel.packet("cohesive") != CONTROL["instructions"]
        or panel.t.CALIBRATION.limit != BASE["limit"]
        or panel.t.sizes(WORK) != CONTROL["size"]
        or panel.image("cohesive") != CONTROL["control"]["image"]
        or sha(WORK.parent / "database.dump") != CONTROL["control"]["database"]
        or sha(panel.t.ROOT / "cohesive") != BASE["wrapper"]
        or read_json(WORK.parent / "positive.json") != CONTROL["checks"]
    ):
        raise ValueError("Baseline parity check failed")
    return {
        "baseline": sha(panel.HERE / "freeze.json"),
        "revision": REVISION,
        "manifest": MANIFEST,
        "cli": panel.t.digest(CLI),
        "starter": panel.t.digest(WORK),
        "schedule": ROWS,
    }


def qualify():
    """Exercise packaged lookup and the reference transaction before freezing the treatment."""
    result = subprocess.check_output(
        ["dotnet", CLI / "Cohesive.Sdk.Cli.dll", "lookup", "ProcessQuery"], cwd=WORK, text=True
    )
    if "ProcessQuery.Match" not in result or "match.IsAmbiguous" not in result:
        raise ValueError(result[:1000])
    if VARIANT == "guarded" and "if (match.Row.Units < 0)" not in json.loads(result)["guidance"]:
        raise ValueError("Stale CLI example")
    panel.control("cohesive", root=ROOT)
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / "freeze.json", pins())
    dump(DEST / "cohesive-inputs.json", panel.t.files(WORK))


async def run():
    """Launch one isolated session per historical slot and collect independent failures."""
    results = await asyncio.gather(
        *(panel.dispatch(row, root=ROOT, tools=ROOT) for row in ROWS), return_exceptions=True
    )
    for result in results:
        if isinstance(result, BaseException):
            raise result


def assess(row):
    """Require exact author packet and controller parity before reusing the shared grader."""

    def configuration(root):
        """Return all dispatch fields except the versioned source manifest."""
        dispatch = read_json(root / row["id"] / "session/dispatch.json")
        dispatch.pop("source")
        return dispatch

    if configuration(panel.ROOT) != configuration(ROOT):
        raise ValueError("Historical dispatch mismatch")
    panel.assess(row, root=ROOT)
    return panel.summarize(row, CONTROL, root=ROOT)


def report():
    """Grade once per saved submission and save all per-trial metrics in launch order."""
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(assess, ROWS))
    with (DEST / "trials.csv").open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    if sys.argv[1] == "stage":
        stage(Path(sys.argv[2]))
    elif sys.argv[1] == "qualify":
        qualify()
    elif pins() != read_json(DEST / "freeze.json"):
        raise ValueError("Treatment changed")
    elif sys.argv[1] == "run":
        asyncio.run(run())
    elif sys.argv[1] == "report":
        report()
    else:
        raise ValueError("Unknown action")
