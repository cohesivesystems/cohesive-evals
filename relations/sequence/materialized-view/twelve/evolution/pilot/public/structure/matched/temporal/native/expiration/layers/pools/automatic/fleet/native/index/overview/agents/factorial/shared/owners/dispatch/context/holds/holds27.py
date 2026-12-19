"""Run the inherited dispatch checks and a real publication-to-dashboard correction sequence."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import contextual_study as prior
import dispatch26
import mutations
from dispatch26 import fleet, groups, replace, schedule
from extend27 import extend
from reference27 import reference

HERE = Path(__file__).resolve().parent
IDS = (*dispatch26.IDS, *(f"EV-27-{i}" for i in range(1, 8)))
FAULTS = [
    ("inclusive-end", "Conventional", "EV-27-1", "at < row.ExpiresAt", "at <= row.ExpiresAt"),
    ("empty-reason", "Cohesive", "EV-27-2", "a.HoldReason is null", "string.IsNullOrEmpty(a.HoldReason)"),
    ("held-first", "Conventional", "EV-27-2", "contributions[i], dispatchPools.Add(key)", "contributions[i], firstPool"),
    ("skip-correction", "Cohesive", "EV-27-3", "=> view.ApplyAsync(before, after);\n}\n\npublic sealed class RouteSearch",
     "=> typeof(T) == typeof(EquipmentHold) ? Task.CompletedTask : view.ApplyAsync(before, after);\n}\n\npublic sealed class RouteSearch"),
]


def starter(matched, slot):
    """Check the exact stage 26 final and all scheduled identity fields."""
    name = slot["name"]
    root = prior.HERE / "results"
    path = root / (name + "-final.cs")
    row, = [r for r in read_json(root / "results.json")["runs"] if r["name"] == name]
    grade = row["final"]
    if (grade["source"] != sha(path) or grade["kind"] != "passed" or not grade["reopened"]
            or grade["passed"] != len(dispatch26.IDS)
            or any(row[k] != slot[k] for k in ("arm", "trial", "repeat", "condition", "variant", "stage"))):
        raise ValueError(name)
    return path


@contextmanager
def checks():
    """Extend the temporary schema, reopen isolation and route read guard without editing prior seals."""
    with dispatch26.checks():
        driver = fleet.qualify17
        path = fleet.labels.HERE / "Labels.cs.txt"
        path.write_text(path.read_text() + (HERE / "Checks.cs.txt").read_text())
        base_schema = fleet.labels.extend
        base_project = driver.project
        base_fixture = driver.visibility.fixture

        def schema(work):
            """Apply the public stage 27 schema after the stage 26 contract."""
            base_schema(work)
            extend(work)

        def project(work, *args):
            """Hide equipment holds at reopen to forbid source-backed retrieval."""
            base_project(work, *args)
            reopen = work / "Reopen.cs"
            anchor = "alter table equipment_pools set schema hidden;"
            reopen.write_text(replace(reopen.read_text(), anchor, anchor + "\n            alter table equipment_holds set schema hidden;"))

        def fixture(work):
            """Keep hold lookups out of Route Search."""
            base_fixture(work)
            path = work / "Program.cs"
            anchor = 'string[] unrelated = ["equipment_pools",'
            path.write_text(replace(path.read_text(), anchor, 'string[] unrelated = ["equipment_holds", "equipment_pools",'))

        with (patch.object(fleet.labels, "extend", schema), patch.object(driver, "project", project),
              patch.object(driver.visibility, "fixture", fixture), patch.object(driver, "IDS", IDS),
              patch.object(fleet.repair_study, "IDS", IDS)):
            yield


def qualify(args):
    """Run positive references or all sixteen unchanged parents in isolated pairs."""
    root = args.output / "controls"
    root.mkdir(parents=True, exist_ok=True)
    refs = args.action == "references"

    def one(slot):
        """Require full positive success or the precise missing hold reason."""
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
        elif result["failed"] != "EV-27-1" or grade["verdicts"]["reason"] != "hold at start":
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
