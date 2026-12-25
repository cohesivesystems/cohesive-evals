"""Compare the command host with migration-only across five randomized pairs."""

import asyncio
import csv
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import command_probe as probe
import layout_panel as layout
import match_panel as base
import panel
import starter_audit
import transcripts
from qualify_transfer import apply

from cohesive_evals.evidence import dump, read_json, sha

ROOT = panel.PRIVATE / "command-325"
DEST = layout.DEST.parent / "pack-extension-08"
CELLS = ("original", "host")
ROWS = [
    dict(row, cell=row["arm"], arm="cohesive")
    for row in panel.blocks(["codex"], ["pack-extension"], list(CELLS), 5, 325)
]


def control(cell):
    """Keep the original task and checks and record the staged source and size."""
    work = ROOT / cell / "cohesive/starter"
    inherited = read_json(base.DEST / "freeze.json")["control"]
    return dict(
        inherited, size=panel.t.sizes(work), control={**inherited["control"], "starter": panel.t.digest(work)}
    )


def pins():
    """Require the original controller and migration-only control against the qualified prototype."""
    if not base.CURRENT or base.pins() != read_json(base.DEST / "freeze.json"):
        raise ValueError("Controller or SDK drift")
    cells = {cell: control(cell) for cell in CELLS}
    if cells["host"]["control"]["starter"] != read_json(probe.DEST / "replay.json")["starterDigest"]:
        raise ValueError("Expected the qualified host starter")
    app = layout.SRC + "Program.cs"
    host = panel.t.files(ROOT / "host/cohesive/starter")
    if panel.t.files(ROOT / "original/cohesive/starter") != {**panel.t.files(base.WORK), app: host[app]}:
        raise ValueError("Expected only the common migration change")
    for cell in CELLS:
        for name in ("checkpoint.json", "database.dump", "positive.json"):
            if sha(ROOT / cell / "cohesive" / name) != sha(base.WORK.parent / name):
                raise ValueError(name)
    return {
        "parent": sha(base.DEST / "freeze.json"),
        "probe": sha(probe.DEST / "replay.json"),
        "migrationProgram": host[app],
        "batchSize": 6,
        "schedule": ROWS,
        "cells": cells,
    }


async def run():
    """Keep pairs together in each batch and skip complete sessions when resuming."""
    plan = read_json(DEST / "freeze.json")
    width = plan["batchSize"]
    for start in range(0, len(ROWS), width):
        if plan != pins():
            raise ValueError("Freeze changed")
        results = await asyncio.gather(
            *(
                panel.dispatch(row, root=ROOT / row["cell"], tools=base.ROOT)
                for row in ROWS[start : start + width]
            ),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result


def assess(row):
    """Compare each dispatch against the same repeat before scoring both grades."""
    cell = row["cell"]
    root = ROOT / cell
    expected = read_json(base.ROOT / f"codex-pack-extension-{row['repeat']}-cohesive/session/dispatch.json")
    expected["source"] = panel.t.files(root / "cohesive/starter")
    if expected != read_json(root / row["id"] / "session/dispatch.json"):
        raise ValueError(row["id"])
    panel.assess(row, root=root)
    return {"cell": cell, **panel.summarize(row, control(cell), root=root)}


def report():
    """Write the complete panel after checking the freeze and archived submissions."""
    if pins() != read_json(DEST / "freeze.json"):
        raise ValueError("Freeze changed")
    with ThreadPoolExecutor(2) as pool:
        transcripts.write_csv(DEST / "trials.csv", list(pool.map(assess, ROWS)))


def qualify():
    """Verify both empty starters, including two migrations, before any paid work."""
    dest = ROOT / "original/cohesive"
    shutil.copytree(base.WORK.parent, dest)
    apply(dest / "starter", probe.HERE / "migration.patch")
    inherited = read_json(base.DEST / "freeze.json")["control"]
    probe.stage(ROOT / "host", inherited["control"])

    def check(cell):
        """Require an absent route, baseline tests and the independent positive control."""
        root = ROOT / cell
        work = root / "cohesive/starter"
        for tests in (True, False):
            result = panel.grade(work, panel.image("cohesive"), arm="cohesive", tests=tests, root=root)
            print(cell, tests, result["kind"], flush=True)
            if tests and result["kind"] != "passed":
                raise ValueError(result)
            if not tests and (
                result["kind"] != "behavioral"
                or result["assertion"] != inherited["checks"][0]
                or result["observed"] != (404, "")
            ):
                raise ValueError(result)
        panel.control("cohesive", root=root)

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(check, CELLS))
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / "freeze.json", pins())


# First completed production write in each original private event stream, by repeat.
FIRST_EDIT = {"original": [24, 36, 29, 34, 28], "host": [24, 20, 27, 23, 25]}


def differences(attempts):
    """Subtract migration-only from the command host within each randomized repeat."""
    paired = {(item["cell"], item["repeat"]): item for item in attempts}
    if len(paired) != len(attempts) or set(paired) != {(row["cell"], row["repeat"]) for row in ROWS}:
        raise ValueError("Expected five distinct pairs")
    result = []
    for repeat in range(1, 6):
        before, after = (paired[cell, repeat] for cell in CELLS)
        delta = {"repeat": repeat}
        for field in (
            "charged",
            "gross",
            "preEditInput",
            "nextInput",
            "remainingInput",
            "outputTokens",
            "sourceBytes",
            "repeatBytes",
            "existingEdited",
            "changedFiles",
            "production",
            "totalProduction",
            "testLines",
            "seconds",
        ):
            delta[field] = round(after[field] - before[field], 3)
        if delta["preEditInput"] + delta["remainingInput"] + delta["outputTokens"] != delta["charged"]:
            raise ValueError("Usage counters disagree")
        result.append(delta)
    return result


def audit():
    """Reconstruct every patch and measure reading before the first production edit."""
    with (DEST / "trials.csv").open() as stream:
        trials = list(csv.DictReader(stream))
    attempts = []
    files = []
    cells = read_json(DEST / "freeze.json")["cells"]
    for row, trial in zip(ROWS, trials, strict=True):
        cell, repeat = row["cell"], row["repeat"]
        if (trial["cell"], int(trial["repeat"]), trial["arm"]) != (cell, repeat, row["arm"]):
            raise ValueError("Unexpected trial order")
        summary, details = starter_audit.audit(
            ROOT / cell, trial, slot_id=row["id"], cutoff=FIRST_EDIT[cell][repeat - 1]
        )
        attempts.append(
            {
                "cell": cell,
                **summary,
                "existingEdited": sum(f["changed"] for f in details if f["starterBytes"]),
                "totalProduction": cells[cell]["size"]["production"] + summary["production"],
                "gross": int(trial["gross"]),
                "testLines": int(trial["testLines"]),
                "seconds": float(trial["seconds"]),
            }
        )
        files.extend({"cell": cell, **detail} for detail in details)
    transcripts.write_csv(DEST / "differences.csv", differences(attempts))
    transcripts.write_csv(DEST / "starter-usage.csv", attempts)
    transcripts.write_csv(DEST / "starter-files.csv", files)


if __name__ == "__main__":
    if sys.argv[1] == "run":
        asyncio.run(run())
    elif sys.argv[1] == "qualify":
        qualify()
    elif sys.argv[1] == "audit":
        audit()
    elif sys.argv[1] == "report":
        report()
    else:
        raise ValueError("Unknown action")
