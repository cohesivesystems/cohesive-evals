"""Qualify stage 25 against each archived parent and independent replacement oracles."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import factorial_study as parent
import fleet
import mutations
from pools import replace

HERE = Path(__file__).resolve().parent
IDS = (*fleet.IDS, *(f"EV-25-{i}" for i in range(1, 7)))
FAULTS = [
    ("count-assignments", "Conventional", "EV-25-2", "EquipmentId)).Distinct().ToArray();",
     "EquipmentId)).ToArray();"),
    ("count-third", "Cohesive", "EV-25-3", "count == 2) bucket", "count >= 2) bucket"),
    ("drop-early", "Conventional", "EV-25-4", "count == 1) bucket", "count is 1 or 2) bucket"),
]


def groups():
    """Keep all eight paired finals and their verification modes, alternating launch order."""
    for i, block in enumerate(parent.groups()):
        variants = {slot["variant"]: slot for slot in block}
        pair = [variants["Conventional"], variants["Automatic"]]
        yield pair[::-1] if i % 2 else pair


def schedule():
    """Yield the sixteen matched slots in controller order."""
    for block in groups():
        yield from block


def starter(matched, slot):
    """Reject any parent other than the verified final for this exact trial and repeat."""
    name = slot["name"]
    root = parent.HERE / "results"
    path = root / (name + "-final.cs")
    row, = [r for r in read_json(root / "results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (grade["source"] != sha(path) or grade["kind"] != "passed" or not grade["reopened"]
            or grade["passed"] != len(fleet.IDS) or row["arm"] != slot["arm"]):
        raise ValueError(name)
    return path


def reference(text, arm):
    """Insert the same supplemental state into the trial-one class on each stack."""
    anchor = "public sealed class FleetPools\n{\n"
    text = replace(text, anchor, anchor + (HERE / "Contention.cs.txt").read_text() + "\n")
    method = "public void Replace(string loadId, Document? current)\n        "
    if arm == "Cohesive":
        return replace(text, method + "=> groups.Replace(loadId, current?.AdditionalEquipment);",
                       method.rstrip() + "\n    {\n        UpdateSharing(loadId, current);\n"
                       "        groups.Replace(loadId, current?.AdditionalEquipment);\n    }")
    anchor = "public void Replace(string loadId, Document? current)\n    {"
    return replace(text, anchor, anchor + "\n        UpdateSharing(loadId, current);")


@contextmanager
def checks():
    """Append the new checks after all inherited checks and retain both allocation counters."""
    with fleet.checks():
        path = fleet.labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Checks.cs.txt").read_text())
        previous = fleet.qualify17.visibility.fixture

        def fixture(work):
            """Expose both-read bytes on success without changing the stage 24 interval."""
            previous(work)
            program = work / "Program.cs"
            program.write_text(replace(program.read_text(), "bytes24, ticks24 =", "bytes24, bytes25, ticks24 ="))

        with (patch.object(fleet.qualify17.visibility, "fixture", fixture),
              patch.object(fleet.qualify17, "IDS", IDS), patch.object(fleet.repair_study, "IDS", IDS)):
            yield


def qualify(args):
    """Grade both reference integrations or every unchanged negative control."""
    root = args.output / "controls"
    root.mkdir(parents=True, exist_ok=True)
    refs = args.action == "references"

    def one(slot):
        """Require a clean positive or the precise missing-method failure."""
        path = starter(args.matched, slot)
        if refs:
            slot = dict(slot, name="reference-" + slot["arm"])
            source = reference(path.read_text(), slot["arm"])
            path = root / (slot["name"] + ".cs")
            path.write_text(source)
        fleet.editions.seal(path, root / slot["name"], slot["name"])
        fleet.qualify17.evaluate(args, root, slot)
        grade = read_json(root / "grades" / slot["name"] / "grade.json")
        result = fleet.repair_study.verdict(grade)
        if refs:
            if result["kind"] != "passed" or not result["reopened"]:
                raise ValueError(slot["name"])
        elif result["failed"] != "EV-25-1" or grade["verdicts"]["reason"] != "Contention contract":
            raise ValueError(slot["name"])

    slots = [s for s in schedule() if not refs or (s["trial"], s["repeat"]) == (1, 1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(one, slots))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("references", "controls", "faults"))
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    with checks():
        if args.action == "faults":
            (args.output / "faults").mkdir()
            with patch.object(mutations, "evaluate", fleet.qualify17.evaluate):
                dump(args.output / "faults.json", [mutations.check(args, f) for f in FAULTS])
        else:
            qualify(args)
