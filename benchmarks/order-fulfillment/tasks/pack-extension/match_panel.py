"""Compare SDK builds or matched CLI discovery variants on frozen fulfillment tasks."""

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
from command_inputs import SNAPSHOT
from sdk_release import upgrade

from cohesive_evals.evidence import dump, read_json, sha

VARIANT = os.environ.get("PACK_SDK", "current")
CURRENT = VARIANT == "current"
HELPER = "tests/Fulfillment.Tests/SnapshotComparison.cs"
SUB = VARIANT == "substitution"
PAIRED = SUB or VARIANT == "compact"
SCENARIO = None
if SUB:
    import substitution as SCENARIO

RUN, CAMPAIGN, REVISION = {
    "current": ("atomic-current", "pack-extension-05", "a8bfd322a122c94dc5d52201de417ada7140d8ef"),
    "substitution": (
        "substitution",
        "sku-substitution-01",
        "e910d9f6ffdb30380baa88d77ac23d300fab29b2",
    ),
    "match": (
        "match-961",
        "pack-extension-02",
        "0c4efa508575147a028247aa02a975127f32a05a",
    ),
    "compact": (
        "compact-cli",
        "pack-extension-04",
        "bb813398352c8accb5ba4c4c2049e8a30f04706b",
    ),
    "guarded": (
        "guard-964",
        "pack-extension-03",
        "7f516b1b848332b164152c00103531afaa4b11f2",
    ),
}[VARIANT]
ROOT = panel.PRIVATE / RUN
DEST = panel.HERE.parents[1] / "campaigns" / CAMPAIGN
BASE = read_json(panel.HERE / "freeze.json")
CONTROL = dict(BASE["arms"]["cohesive"])
ROWS = [r for r in BASE["schedule"] if r["arm"] == "cohesive"]
if SUB:
    CONTROL = dict(CONTROL, instructions=SCENARIO.instructions(panel.STYLE["cohesive"]))
if PAIRED:
    task, seed = ("sku-substitution", 311) if SUB else ("pack-extension", 306)
    ROWS = [
        {**row, "arm": "cohesive", "discovery": row["arm"]}
        for row in panel.blocks(["codex"], [task], ["existing", "compact"], 5, seed)
    ]
WORK = ROOT / "cohesive/starter"
CLI = ROOT / "tools/Cohesive.Sdk.Cli"
MANIFEST = sha(DEST / "dependency-manifest.json")
if read_json(DEST / "dependency-manifest.json")["sourceRevision"] != REVISION:
    raise ValueError("Wrong SDK release")


def stage(cli, compact=None):
    """Upgrade a pristine copy using the verified private release and offline project locks."""
    source = panel.ROOT / "cohesive"
    if panel.t.digest(source / "starter") != BASE["arms"]["cohesive"]["control"]["starter"]:
        raise ValueError("Historical starter changed")
    shutil.copytree(source / "starter", WORK)
    if CURRENT:
        shutil.copyfile(SNAPSHOT, WORK / HELPER)
    if SUB:
        fixture = WORK / SCENARIO.FIXTURE
        fixture.write_bytes(SCENARIO.fixture(fixture.read_bytes()))
    for name in ("database.dump", "checkpoint.json"):
        shutil.copyfile(source / name, WORK.parent / name)
    shutil.copytree(cli, CLI)
    if PAIRED:
        target = ROOT / "compact/tools/Cohesive.Sdk.Cli"
        shutil.copytree(CLI, target)
        shutil.copyfile(compact / "Cohesive.Sdk.Discovery.dll", target / "Cohesive.Sdk.Discovery.dll")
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
        original = (SNAPSHOT if CURRENT and name == HELPER else old / name).read_bytes()
        if SUB and name == SCENARIO.FIXTURE:
            original = SCENARIO.fixture(original)
        if name.endswith(".csproj"):
            original = original.replace(b"689adb2b", REVISION[:8].encode())
        if original != (WORK / name).read_bytes():
            raise ValueError(name)
    if CURRENT:
        if sha(WORK / HELPER) != sha(SNAPSHOT):
            raise ValueError("Missing or modified snapshot helper")
        CONTROL.update(
            size=panel.t.sizes(WORK),
            control={**BASE["arms"]["cohesive"]["control"], "starter": panel.t.digest(WORK)},
        )
    if SUB:
        inherited = BASE["arms"]["cohesive"]["control"]
        observations = read_json(WORK.parent / "positive.json")
        if len(observations) != 38 or observations[-1] != "stored-race-b-1-0":
            raise ValueError("Incomplete substitution control")
        CONTROL.update(
            size=panel.t.sizes(WORK),
            checks=observations,
            control={"image": inherited["image"], "database": inherited["database"], "starter": panel.t.digest(WORK)},
        )
    actual = [
        subprocess.check_output(["codex", "--version"], text=True).strip(),
        panel.t.codex.MODEL,
    ]
    if (
        actual != BASE["controller"]
        or sha(panel.BINARY) != BASE["binary"]
        or (not SUB and panel.packet("cohesive") != CONTROL["instructions"])
        or panel.t.CALIBRATION.limit != BASE["limit"]
        or panel.t.sizes(WORK) != CONTROL["size"]
        or panel.image("cohesive") != CONTROL["control"]["image"]
        or sha(WORK.parent / "database.dump") != CONTROL["control"]["database"]
        or sha(panel.t.ROOT / "cohesive") != BASE["wrapper"]
        or read_json(WORK.parent / "positive.json") != CONTROL["checks"]
    ):
        raise ValueError("Baseline parity check failed")
    treatment = {}
    if CURRENT:
        treatment = {"catalogRevision": "e55ce398674e3935611dfc867f813083f3704498", "control": CONTROL}
    if PAIRED:
        modified = ROOT / "compact/tools/Cohesive.Sdk.Cli"
        before, after = panel.t.files(CLI), panel.t.files(modified)
        delta = {name for name in set(before) | set(after) if before.get(name) != after.get(name)}
        if delta != {"Cohesive.Sdk.Discovery.dll"}:
            raise ValueError("Expected only a discovery assembly change")
        treatment = {
            "compactCli": panel.t.digest(modified),
            "catalogRevision": "eaecb3cc114bbd83ad83bd0048a7b0a6ad00dbc9",
            "discovery": [before["Cohesive.Sdk.Discovery.dll"], after["Cohesive.Sdk.Discovery.dll"]],
        }
    return {
        **treatment,
        **({"control": CONTROL, "scenario": sha(Path(SCENARIO.__file__))} if SUB else {}),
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
    if CURRENT or PAIRED:
        for tools in ((ROOT,) if CURRENT else (ROOT, ROOT / "compact")):
            binary = tools / "tools/Cohesive.Sdk.Cli/Cohesive.Sdk.Cli.dll"
            for symbol in ("Process.Atomic", "ProcessQuery", "PrepareAtomic", "MapAtomicPost"):
                page = subprocess.check_output(["dotnet", binary, "lookup", symbol], cwd=WORK, text=True)
                if ("learn atomic-post" in page) != (CURRENT or tools != ROOT):
                    raise ValueError(f"Unexpected discovery guidance for {symbol}")
    if CURRENT:
        def lookup(symbol):
            """Read a packaged lookup page for the default CLI and SDK."""
            return json.loads(subprocess.check_output(
                ["dotnet", CLI / "Cohesive.Sdk.Cli.dll", "lookup", symbol], cwd=WORK, text=True
            ))

        for symbol in ("ProcessQuery", "DomainModelDsl.Source"):
            if "using Cohesive.Transitions.Authoring;" not in lookup(symbol).get("guidance", ""):
                raise ValueError(f"Missing domain source import for {symbol}")
        if not lookup("WithConflictRetries")["items"]:
            raise ValueError("Missing PostgreSQL retry API")
    if CURRENT or SUB:
        tests = panel.grade(WORK, panel.image("cohesive"), arm="cohesive", tests=True, root=ROOT)
        if tests["kind"] != "passed":
            raise ValueError(tests)
    panel.control("cohesive", root=ROOT, scenario=SCENARIO)
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / "freeze.json", pins())
    dump(DEST / "cohesive-inputs.json", panel.t.files(WORK))


async def run():
    """Launch one isolated session per scheduled slot and collect independent failures."""
    # Keep each concurrent pair together. At most three pairs share the host.
    for offset in range(0, len(ROWS), 6):
        if pins() != read_json(DEST / "freeze.json"):
            raise ValueError("Input drift")
        batch = ROWS[offset : offset + 6]
        results = await asyncio.gather(
            *(
                panel.dispatch(
                    row,
                    root=ROOT,
                    instructions=CONTROL["instructions"],
                    tools=ROOT / "compact" if row.get("discovery") == "compact" else ROOT,
                )
                for row in batch
            ),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result


def assess(row):
    """Require exact author packet and controller parity before reusing the shared grader."""

    def configuration(root):
        """Return all dispatch fields except the versioned source manifest."""
        slot = f"codex-pack-extension-{row['repeat']}-cohesive" if root == panel.ROOT else row["id"]
        dispatch = read_json(root / slot / "session/dispatch.json")
        dispatch.pop("source")
        return dispatch

    original = configuration(panel.ROOT)
    if SUB:
        original["packet"] = original["packet"].replace(
            BASE["arms"]["cohesive"]["instructions"], CONTROL["instructions"]
        )
    if original != configuration(ROOT):
        raise ValueError("Historical dispatch mismatch")
    panel.assess(row, root=ROOT, scenario=SCENARIO)
    metrics = panel.summarize(row, CONTROL, root=ROOT)
    if PAIRED:
        metrics["discovery"] = row["discovery"]
    return metrics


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
        stage(Path(sys.argv[2]), Path(sys.argv[3]) if PAIRED else None)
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
