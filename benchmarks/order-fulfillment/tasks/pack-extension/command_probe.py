"""Compare observed edit sites with a one-file command port on the original frozen SDK."""

import csv
import os
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path

import layout_panel as layout
import panel
import starter_audit
import transcripts
from qualify_transfer import apply

from cohesive_evals.evidence import dump, read_json, sha

HERE = panel.HERE / "command-host"
DEST = layout.DEST.parent / "pack-extension-07"
SOURCE = panel.PRIVATE / "atomic-current/cohesive"
SURFACE = ("OrderCommands.cs", "OrderState.cs")


def exposure(rows):
    """Count pre-edit source matches and changes per existing file, excluding newly authored files."""
    files = defaultdict(dict)
    for row in rows:
        if not int(row["starterBytes"]):
            continue
        slots = files[row["file"]]
        key = row["cell"], int(row["repeat"])
        if key in slots:
            raise ValueError("Duplicate file observation")
        slots[key] = row
    result = []
    for name, slots in sorted(files.items()):
        records = slots.values()
        result.append(
            {
                "file": Path(name).name,
                "present": len(slots),
                "read": sum(int(r["matchedBytes"]) > 0 for r in records),
                "edited": sum(r["changed"] == "True" for r in records),
                "returned": sum(int(r["matchedBytes"]) for r in records),
                "unchangedBytes": sum(int(r["matchedBytes"]) for r in records if r["changed"] == "False"),
            }
        )
    return result


def stage(root, control):
    """Apply migration and registration independently of the saved command and its tests."""
    folder = root / "cohesive"
    work = folder / "starter"
    if (
        panel.t.digest(SOURCE / "starter") != control["starter"]
        or sha(SOURCE / "database.dump") != control["database"]
    ):
        raise ValueError("Original starter or database changed")
    shutil.copytree(SOURCE / "starter", work)
    shutil.copyfile(SOURCE / "database.dump", folder / "database.dump")
    dump(folder / "checkpoint.json", {"databaseSha256": control["database"]})
    apply(work, HERE / "migration.patch")
    migrated = panel.t.sizes(work)
    apply(work, HERE / "registration.patch")
    for name in SURFACE:
        shutil.copyfile(HERE / name, work / layout.SRC / name)
    return work, migrated


def port(work, patch, expected):
    """Add one production file and replay the archived test edits, changing only the stock handle."""
    if sha(patch) != expected:
        raise ValueError("Unexpected participant patch")
    solution = work.parents[1] / "solution"
    shutil.copytree(work, solution)
    shutil.copyfile(HERE / "ExtendPack.cs", solution / layout.SRC / "ExtendPack.cs")
    subprocess.run(
        ["git", "apply", "--no-index", "--include=tests/*", str(patch.resolve())],
        cwd=solution,
        check=True,
        env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(solution.parent)),
    )
    test = solution / "tests/Fulfillment.Tests/Program.cs"
    before = test.read_text()
    old = "new FulfillmentDomain().InventoryTransitions.ExtendPackStock"
    if before.count(old) != 1:
        raise ValueError("Expected one direct stock test binding")
    test.write_text(before.replace(old, "new ExtendPack(new FulfillmentDomain()).Stock"))
    return solution


def replay(root, original, patch_hash):
    """Verify the empty route, independent positive control and actual solution on clean restores."""
    work, migrated = stage(root, original["control"])
    patch = layout.folder("original") / "codex-pack-extension-2-original/evidence/submission.patch"
    solution = port(work, patch, patch_hash)

    def grade(path, tests=False):
        """Report setup and compilation failures separately from individual failed checks."""
        result = panel.grade(path, original["control"]["image"], arm="cohesive", tests=tests, root=root)
        print(path.name, "tests" if tests else "application", result["kind"], flush=True)
        if result["kind"] not in ("passed", "behavioral"):
            raise RuntimeError(result)
        return result

    empty = grade(work)
    if empty.get("assertion") != original["checks"][0] or empty.get("observed") != (404, ""):
        raise ValueError(empty)
    panel.control("cohesive", root=root)
    if read_json(work.parent / "positive.json") != original["checks"]:
        raise ValueError("Positive control drift")
    for path in (work, solution):
        tests = grade(path, tests=True)
        if tests["kind"] != "passed":
            raise ValueError(tests)
    result = grade(solution)
    if result["kind"] != "passed" or result["checks"] != original["checks"]:
        raise ValueError(result)
    return {
        "parent": sha(layout.DEST / "freeze.json"),
        "participantPatch": patch_hash,
        "original": original["size"],
        "migration": migrated,
        "starter": panel.t.sizes(work),
        "port": panel.t.sizes(solution),
        "starterDigest": panel.t.digest(work),
        "portDigest": panel.t.digest(solution),
        "surface": {name: starter_audit.loc((HERE / name).read_text()) for name in SURFACE},
        "missingRoute": empty["observed"][0],
        "positiveChecks": len(original["checks"]),
        "portChecks": len(result["checks"]),
        "starterTests": "passed",
        "portTests": "passed",
    }


def main():
    """Export reproducible aggregate evidence only after all offline controls pass."""
    original = read_json(layout.DEST / "freeze.json")["cells"]["original"]
    with (layout.DEST / "trials.csv").open() as stream:
        (trial,) = (r for r in csv.DictReader(stream) if r["cell"] == "original" and r["repeat"] == "2")
    with (layout.DEST / "starter-files.csv").open() as stream:
        files = exposure(csv.DictReader(stream))
    with tempfile.TemporaryDirectory(dir=panel.PRIVATE) as directory:
        evidence = replay(Path(directory), original, trial["patch"])
    DEST.mkdir(parents=True, exist_ok=True)
    dump(DEST / "replay.json", evidence)
    transcripts.write_csv(DEST / "exposure.csv", files)


if __name__ == "__main__":
    main()
