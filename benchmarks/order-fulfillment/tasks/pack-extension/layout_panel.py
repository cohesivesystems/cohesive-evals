"""Cross domain source layout and navigation in matched, independently graded pack sessions."""

import asyncio
import csv
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor

import match_panel as base
import panel
import starter_audit
import transcripts

from cohesive_evals.evidence import dump, read_json, sha

ROOT = panel.PRIVATE / "layout-321"
DEST = panel.HERE.parents[1] / "campaigns/pack-extension-06"
SRC = "src/Fulfillment.Application/"
DOMAIN = SRC + "FulfillmentDomain.cs"
CELLS = {"original": (False, False), "index": (False, True), "split": (True, False), "both": (True, True)}
ROWS = [
    dict(row, cell=row["arm"], arm="cohesive")
    for row in panel.blocks(["codex"], ["pack-extension"], list(CELLS), 5, 321)
]


def folder(cell):
    """Select a source tree independently of whether the prompt includes the index."""
    return ROOT / ("split" if CELLS[cell][0] else "original")


def instructions(cell):
    """Give indexed sessions equivalent navigation facts using their actual file names."""
    split, index = CELLS[cell]
    packet = panel.packet("cohesive")
    if not index:
        return packet
    transitions = "FulfillmentTransitions" if split else "FulfillmentDomain"
    process = "FulfillmentProcess" if split else "FulfillmentDomain"
    return (
        packet
        + f"""
File index for src/Fulfillment.Application
- FulfillmentDomain.cs defines the entity handles, records and relationships.
- {transitions}.cs contains OrderTransitions, InventoryTransitions and ReservationTransitions.
- {process}.cs contains the existing fulfillment process.
- FulfillmentQueries.cs declares projections. FulfillmentPostgresMappings.cs maps stored fields.
- FulfillmentBackend.cs binds storage and configures HTTP endpoints. Program.cs starts the host.
- Contracts.cs defines the backend interface and response records.
"""
    )


def split_files(source):
    """Partition the hash-pinned domain file at declaration boundaries, repeating only the header."""
    lines = source.splitlines(keepends=True)
    if len(lines) != 342 or not lines[298].startswith("/// <summary>Canonical multi-entity"):
        raise ValueError("Unexpected domain source")
    header = lines[:12]
    return {
        DOMAIN: "".join(lines[:107]),
        SRC + "FulfillmentTransitions.cs": "".join(header + lines[107:173] + lines[213:298]),
        SRC + "FulfillmentProcess.cs": "".join(header + lines[173:213] + lines[298:]),
    }


def control(cell):
    """Combine inherited independent checks and database with the layout-specific source and prompt."""
    work = folder(cell) / "cohesive/starter"
    inherited = read_json(base.DEST / "freeze.json")["control"]
    return dict(
        inherited,
        instructions=instructions(cell),
        size=panel.t.sizes(work),
        control={**inherited["control"], "starter": panel.t.digest(work)},
    )


def pins():
    """Reject any changes outside the three declared paths or the frozen index."""
    if not base.CURRENT or base.pins() != read_json(base.DEST / "freeze.json"):
        raise ValueError("Expected qualified compact SDK and CLI")
    original = panel.t.files(base.WORK)
    parts = split_files((base.WORK / DOMAIN).read_text())
    for cell in ("original", "split"):
        parent = folder(cell) / "cohesive"
        actual = panel.t.files(parent / "starter")
        if cell == "split":
            for name, text in parts.items():
                if (parent / "starter" / name).read_text() != text:
                    raise ValueError(name)
                actual.pop(name)
        expected = original if cell == "original" else {k: v for k, v in original.items() if k != DOMAIN}
        if actual != expected:
            raise ValueError("Unexpected source changes")
        for name in ("database.dump", "checkpoint.json", "positive.json"):
            if sha(parent / name) != sha(base.WORK.parent / name):
                raise ValueError(name)
    return {
        "parent": sha(base.DEST / "freeze.json"),
        "schedule": ROWS,
        "batchSize": 8,
        "cells": {cell: control(cell) for cell in CELLS},
    }


def qualify():
    """Reuse the verified original and run the suite and PostgreSQL control on the split copy."""
    for cell in ("original", "split"):
        parent = folder(cell) / "cohesive"
        shutil.copytree(base.WORK.parent, parent)
        if cell == "split":
            for name, body in split_files((base.WORK / DOMAIN).read_text()).items():
                (parent / "starter" / name).write_text(body)
    root = folder("split")
    result = panel.grade(
        root / "cohesive/starter", panel.image("cohesive"), arm="cohesive", tests=True, root=root
    )
    if result["kind"] != "passed":
        raise ValueError(result)
    panel.control("cohesive", root=root)
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / "freeze.json", pins())


async def run():
    """Dispatch complete randomized blocks, preserving all saved slots on interruption."""
    plan = read_json(DEST / "freeze.json")
    width = plan["batchSize"]
    for start in range(0, len(ROWS), width):
        if pins() != plan:
            raise ValueError("Layout freeze changed")
        results = await asyncio.gather(
            *(
                panel.dispatch(
                    row, root=folder(row["cell"]), tools=base.ROOT, instructions=instructions(row["cell"])
                )
                for row in ROWS[start : start + width]
            ),
            return_exceptions=True,
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result


def assess(row):
    """Require controller parity with the same repeat before replaying the saved patch."""
    cell = row["cell"]
    root = folder(cell)
    original = read_json(base.ROOT / f"codex-pack-extension-{row['repeat']}-cohesive/session/dispatch.json")
    saved = read_json(root / row["id"] / "session/dispatch.json")
    original["source"] = panel.t.files(root / "cohesive/starter")
    original["packet"] = original["packet"].replace(panel.packet("cohesive"), instructions(cell))
    if original != saved:
        raise ValueError(f"Dispatch drift in {row['id']}")
    panel.assess(row, root=root)
    return {"cell": cell, **panel.summarize(row, control(cell), root=root)}


def report():
    """Export only the complete, independently graded panel."""
    if pins() != read_json(DEST / "freeze.json"):
        raise ValueError("Layout freeze changed")
    with ThreadPoolExecutor(2) as pool:
        transcripts.write_csv(DEST / "trials.csv", list(pool.map(assess, ROWS)))


# One-based first production write events reviewed in the original private logs, by repeat.
FIRST_EDIT = {
    "original": [31, 19, 29, 50, 30],
    "index": [22, 23, 26, 37, 24],
    "split": [28, 30, 32, 37, 22],
    "both": [20, 29, 25, 25, 25],
}


def differences(attempts):
    """Compare each factor within a repeat while holding the other factor constant."""
    by_key = {(row["cell"], row["repeat"]): row for row in attempts}
    if len(by_key) != len(attempts) or len(by_key) != len(ROWS):
        raise ValueError("Expected all distinct slots")
    result = []
    for factor, pairs in (
        ("split", (("original", "split"), ("index", "both"))),
        ("index", (("original", "index"), ("split", "both"))),
    ):
        for control_cell, treatment in pairs:
            for repeat in range(1, 6):
                left = by_key[control_cell, repeat]
                right = by_key[treatment, repeat]
                delta = {"factor": factor, "repeat": repeat, "from": control_cell, "to": treatment}
                for field in (
                    "preEditInput",
                    "nextInput",
                    "remainingInput",
                    "outputTokens",
                    "charged",
                    "sourceBytes",
                    "repeatBytes",
                    "changedFiles",
                    "production",
                ):
                    delta[field] = right[field] - left[field]
                if (
                    delta["preEditInput"] + delta["remainingInput"] + delta["outputTokens"]
                    != delta["charged"]
                ):
                    raise ValueError("Charged usage does not reconcile")
                result.append(delta)
    return result


def audit():
    """Reconcile every trial with its grade, transcript and patch, including budget stops."""
    with (DEST / "trials.csv").open() as stream:
        trials = list(csv.DictReader(stream))
    attempts = []
    files = []
    for row, trial in zip(ROWS, trials, strict=True):
        cell = row["cell"]
        repeat = row["repeat"]
        if (trial["cell"], int(trial["repeat"]), trial["arm"]) != (cell, repeat, row["arm"]):
            raise ValueError("Trial order changed")
        summary, details = starter_audit.audit(
            folder(cell), trial, slot_id=row["id"], cutoff=FIRST_EDIT[cell][repeat - 1]
        )
        attempts.append({"cell": cell, **summary})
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
