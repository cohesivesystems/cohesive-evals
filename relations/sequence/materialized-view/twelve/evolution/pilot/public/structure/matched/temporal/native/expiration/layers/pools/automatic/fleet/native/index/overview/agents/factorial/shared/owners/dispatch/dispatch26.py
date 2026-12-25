"""Qualify the carrier and pool report against the exact native owner-aware parents."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import mutations
import owner_study as prior
import sharing
from sharing import fleet, groups, replace, schedule

HERE = Path(__file__).resolve().parent
IDS = (*sharing.IDS, *(f"EV-26-{i}" for i in range(1, 8)))
FAULTS = [
    ("single-stop", "Conventional", "EV-26-2", "doc.Stops.Count < 2", "doc.Stops.Count < 1"),
    ("named-sharing", "Cohesive", "EV-26-3", "line.Unit.TypeName is null ? line.Unit.EquipmentId : null",
     "line.Unit.EquipmentId"),
    ("collapse-carriers", "Conventional", "EV-26-4", "doc.CarrierName, g.Key", 'doc.CarrierName ?? "", g.Key'),
    ("stale-eligibility", "Cohesive", "EV-26-5", "doc is { Stops.Count: >= 2 }",
     "doc is { Stops.Count: >= 2 or 0 }"),
]


def starter(matched, slot):
    """Require the exact successful final of the previous paired SDK cohort."""
    name = slot["name"]
    root = prior.HERE / "results"
    path = root / (name + "-final.cs")
    row, = [r for r in read_json(root / "results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (grade["source"] != sha(path) or grade["kind"] != "passed" or not grade["reopened"]
            or grade["passed"] != len(sharing.IDS) or any(row[k] != v for k, v in slot.items())):
        raise ValueError(name)
    return path


def reference(text, arm):
    """Wire the reviewed extension into the trial-one implementation of each stack."""
    anchor = "public sealed class FleetPools\n{\n"
    text = replace(text, anchor, anchor + (HERE / (arm + ".cs.txt")).read_text())
    method = "    public void Replace(string loadId, Document? current)\n"
    if arm == "Cohesive":
        constructor = "    public FleetPools()\n    {\n"
        text = replace(text, constructor, constructor + (HERE / "Measures.cs.txt").read_text())
        text = replace(text, method + "        => groups.Replace(loadId, current?.AdditionalEquipment);",
                       method + "    {\n        groups.Replace(loadId, current?.AdditionalEquipment);\n    }")
    return replace(text, method + "    {", method + "    {\n        TrackDispatch(loadId, current);")


@contextmanager
def checks():
    """Append the dispatch oracle and a third independent allocation interval."""
    with sharing.checks():
        path = fleet.labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Checks.cs.txt").read_text())
        previous = fleet.qualify17.visibility.fixture

        def fixture(work):
            """Include the three-read allocation in the successful driver's verdict."""
            previous(work)
            program = work / "Program.cs"
            program.write_text(replace(program.read_text(), "bytes25, ticks24 =", "bytes25, bytes26, ticks24 ="))

        with (patch.object(fleet.qualify17.visibility, "fixture", fixture),
              patch.object(fleet.qualify17, "IDS", IDS), patch.object(fleet.repair_study, "IDS", IDS)):
            yield


def qualify(args):
    """Run positive references or all sixteen unchanged parents in isolated pairs."""
    root = args.output / "controls"
    root.mkdir(parents=True, exist_ok=True)
    refs = args.action == "references"

    def one(slot):
        """Require full positive success or the precise missing dispatch method."""
        path = starter(args.matched, slot)
        if refs:
            slot = dict(slot, name="reference-" + slot["arm"])
            text = reference(path.read_text(), slot["arm"])
            path = root / (slot["name"] + ".cs")
            path.write_text(text)
        fleet.editions.seal(path, root / slot["name"], slot["name"])
        fleet.qualify17.evaluate(args, root, slot)
        grade = read_json(root / "grades" / slot["name"] / "grade.json")
        result = fleet.repair_study.verdict(grade)
        if refs:
            if result["kind"] != "passed" or not result["reopened"]:
                raise ValueError(slot["name"])
        elif result["failed"] != "EV-26-1" or grade["verdicts"]["reason"] != "Dispatch contract":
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
