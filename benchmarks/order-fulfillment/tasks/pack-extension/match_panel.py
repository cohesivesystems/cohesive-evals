"""Compare SDK #961 to the historical Cohesive slots without relaunching baseline authors."""

import asyncio
import csv
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import panel
from sdk_release import upgrade

from cohesive_evals.evidence import dump, read_json, sha

ROOT = panel.PRIVATE / "match-961"
DEST = panel.HERE.parents[1] / "campaigns/pack-extension-02"
BASE = read_json(panel.HERE / "freeze.json")
CONTROL = BASE["arms"]["cohesive"]
ROWS = [r for r in BASE["schedule"] if r["arm"] == "cohesive"]
WORK = ROOT / "cohesive/starter"
CLI = ROOT / "tools/Cohesive.Sdk.Cli"
MANIFEST = "5e16e172a9e1a1dd057d6919ab9f2b1c2e481bbc81bdb7c539935c31c1c17b16"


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
            original = original.replace(b"689adb2b", b"0c4efa50")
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
        "revision": "0c4efa508575147a028247aa02a975127f32a05a",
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
