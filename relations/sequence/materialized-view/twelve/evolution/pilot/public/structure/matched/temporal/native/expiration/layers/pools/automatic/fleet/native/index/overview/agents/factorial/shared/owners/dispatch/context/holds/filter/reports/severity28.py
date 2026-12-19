"""Qualify fixed sharing thresholds on the inherited stage 27 database and dashboard fixtures."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import filter_study as prior
import holds27
from holds27 import fleet, groups, mutations, replace, schedule
from severity_reference import reference

HERE = Path(__file__).resolve().parent
IDS = (*holds27.IDS, *(f"EV-28-{i}" for i in range(1, 7)))
FAULTS = [
    ("accept-five", "Conventional", "EV-28-1", "minimumLoads is < 2 or > 4", "minimumLoads is < 2 or > 5"),
    ("watch-only", "Cohesive", "EV-28-2", "sharedUnits[minimumLoads - 2]", "sharedUnits[0]"),
    ("named-escalation", "Cohesive", "EV-28-2", "a.TypeName is null ? a.EquipmentId : null, level",
     "a.TypeName is null || level > 2 ? a.EquipmentId : null, level"),
    ("miss-demotion", "Conventional", "EV-28-2", "totals.SharedUnnamedUnits[crossed - 2]--;",
     "if (crossed != 3) totals.SharedUnnamedUnits[crossed - 2]--;"),
]


@contextmanager
def checks():
    """Parameterize the two independent full recomputations, preserving level two by default."""
    with holds27.checks():
        path = fleet.labels.HERE / "Labels.cs.txt"
        text = path.read_text()
        for stage, key in ((25, "a"), (26, "x")):
            signature = f"Oracle{stage}(IEnumerable<Document> docs"
            text = replace(text, signature + ")", signature + ", int level = 2)")
            owners = f"Select({key} => {key}.Id).Distinct().Count() >= "
            text = replace(text, owners + "2)))", owners + "level)))")
        path.write_text(text + (HERE / "Checks.cs.txt").read_text())
        previous = fleet.qualify17.visibility.fixture

        def fixture(work):
            """Keep the new allocation interval separate from the existing dashboard measurements."""
            previous(work)
            program = work / "Program.cs"
            program.write_text(replace(program.read_text(), "bytes26, ticks24 =", "bytes26, bytes28, ticks24 ="))

        with (patch.object(fleet.qualify17.visibility, "fixture", fixture),
              patch.object(fleet.qualify17, "IDS", IDS), patch.object(fleet.repair_study, "IDS", IDS)):
            yield


def starter(matched, slot):
    """Check the exact stage 27 final and all scheduled identity fields."""
    name = slot["name"]
    root = prior.HERE / "results"
    path = root / (name + "-final.cs")
    row, = [r for r in read_json(root / "results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (grade["source"] != sha(path) or grade["kind"] != "passed" or not grade["reopened"]
            or grade["passed"] != len(holds27.IDS)
            or any(row[k] != slot[k] for k in ("arm", "trial", "repeat", "condition", "variant", "stage"))):
        raise ValueError(name)
    return path


def qualify(args):
    """Run positive references or all sixteen unchanged parents in isolated pairs."""
    root = args.output / "controls"
    root.mkdir(parents=True, exist_ok=True)
    refs = args.action == "references"

    def one(slot):
        """Require full positive success or the precise missing overloads."""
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
        elif result["failed"] != "EV-28-1" or grade["verdicts"]["reason"] != "severity overloads":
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
