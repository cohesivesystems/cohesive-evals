"""Freeze only cases with the intended named failure and observed failure signature."""
import argparse
import json
from pathlib import Path
import shutil

from baseline import apply_guide
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from controls import inputs
from report import result
from seeds import mutate, original, schedule, TARGETS
from turn import files, verify

HERE = Path(__file__).resolve().parent


def barrier(folder, slot, grade):
    """Reject accidental compiler, provider, setup or unrelated behavioral failures."""
    kind, arm = slot["kind"], slot["arm"]
    verdict = result(grade, 12, slot["name"])
    if kind == "clean" and verdict["kind"] == "passed":
        return "clean"
    if kind == "stale" or (kind == "duplicate" and arm == "Cohesive"):
        phase, marker, label = {
            ("stale", "Cohesive"): ("build", "CS1061: 'FacilityAlias' does not contain a definition for 'SiteId'", "compiler"),
            ("stale", "Conventional"): ("runtime", "42703: column a.site_id does not exist", "database"),
            ("duplicate", "Cohesive"): ("runtime", "Select two distinct lookup columns.", "model validation")
        }[kind, arm]
        if grade["kind"] == phase and marker in (folder / (phase + ".log")).read_text():
            return label
        raise ValueError(slot["name"])
    target = {**TARGETS, "reverse": "EV-12-2", "duplicate": "EV-10-1"}.get(kind)
    if verdict["kind"] != "behavior" or not target or verdict["failed"] != target:
        raise ValueError(slot["name"])
    reason = grade["verdicts"]["reason"]
    if kind in ("precedence", "identity", "duplicate"):
        expected, actual = reason.removeprefix("document A expected ").split(" got ")
        before, after = json.loads(expected), json.loads(actual)
        if kind == "identity":
            good, bad = [[a["AssignmentId"] for a in r["AdditionalEquipment"]] for r in (before, after)]
            if (good, bad) != (["a","b","z"], ["e","new","e"]):
                raise ValueError(reason)
        elif [[s["FacilityName"] for s in r["Stops"]] for r in (before, after)] != [["",""],["West","West"]]:
            raise ValueError(reason)
    elif reason != {"move": "affected roots expected [A,B] got [B]",
                    "cancellation": "affected roots expected [A] got []",
                    "reverse": "affected roots expected [] got [A]"}[kind]:
        raise ValueError(reason)
    return "incorrect behavior"


def prepare(args, *, cases=inputs, plan=schedule, mutation=mutate, classify=barrier,
            render=None, sealed=("diagnosis.md","repair.md","seeds.py","design.py")):
    """Validate all controls, then build anonymous participant directories with no grading files."""
    parent = verify(args.locked)
    records = []
    scheduled = list(plan())
    for slot in cases():
        name = slot["name"]
        clean = original(args.matched, slot)
        content, line = mutation(clean.read_text(), slot)
        supplied = args.controls / "inputs" / name / "submission.cs"
        folder = args.controls / "grades" / name
        grade = read_json(folder / "grade.json")
        if (supplied.read_text() != content or grade["source"] != sha(supplied) or grade["name"] != name
                or grade["calibration"] or "diagnosticProbe" in grade):
            raise ValueError(name)
        record = dict(**slot, clean=sha(clean), supplied=sha(supplied), line=line,
                      barrier=classify(folder, slot, grade), grade=result(grade, 12, name))
        records.append(record)
        if slot not in scheduled:
            continue
        arm = slot["arm"]
        packet = args.locked / (arm+"12")
        target = args.output / name
        work = target / "work"
        shutil.copytree(packet / "work", work)
        shutil.copyfile(supplied, work / "Search.cs")
        apply_guide(args.matched, work, arm)
        requirements = (packet / "request.md").read_text()
        header = render(slot) if render else (HERE / "diagnosis.md").read_text()
        prompt = header + "\n" + requirements[requirements.index("## 1. Paged backfill"):]
        (target / "prompt.md").write_text(CALIBRATION.prompt(prompt))
        record["files"] = files(target)
    dump(args.output / "manifest.json", dict(schedule=scheduled, controls=records,
         parent=sha(args.locked/"manifest.json"), cumulative=sha(args.matched/"chains/results/results.json"),
         model=parent["models"]["gpt"], image=parent["image"], binary=parent["execServer"],
         tokens=parent["tokens"], seconds=parent["seconds"],
         sealed={key:sha(HERE/key) for key in sealed}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "controls", "output"):
        parser.add_argument(key, type=Path)
    prepare(parser.parse_args())
