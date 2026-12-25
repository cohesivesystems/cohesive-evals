"""Test whether the inherited assignment observer recognizes a one-to-one view."""
import argparse
from pathlib import Path
import sys
from unittest.mock import patch
from cohesive_evals.evidence import read_json, dump, sha
from expiry import checks, instrument, qualify17, replace
from repair_study import verdict
from study import seal


def recognize(work, *args):
    """Apply the same assignment key and bound checks to the verified view name."""
    instrument(work, *args)
    probe = work / "Probe.cs"
    anchor = 'if (text.Contains("from equipment_assignments ") && values.FirstOrDefault() is string[] owners)'
    probe.write_text(replace(probe.read_text(), anchor,
        'if ((text.Contains("from equipment_assignments ") || text.Contains("from equipment_assignments_with_offer ")) && values.FirstOrDefault() is string[] owners)'))


def replay(args):
    """Check both checkpoints with application, images and expected pages unchanged."""
    folder = args.output / "view"
    folder.mkdir()
    name = "Cohesive-2-2"
    rows = []
    with checks(), patch.object(qualify17, "project", recognize):
        for phase in ("draft", "final"):
            source = args.output / phase / name / "submission.cs"
            parent = read_json(args.output / phase / "grades" / name / "grade.json")
            key = name + "-" + phase
            seal(source, folder / key, key)
            qualify17.evaluate(args, folder, dict(name=key, arm="Cohesive", stage=14))
            grade = read_json(folder / "grades" / key / "grade.json")
            if (any(parent[k] != grade[k] for k in ("images","source","scorer"))
                    or grade["source"] != sha(source) or parent["verdicts"]["failed"] != "EV-11-1"):
                raise ValueError(key)
            rows.append(dict(name=key, source=sha(source), outcome=verdict(grade)))
    dump(folder / "view.json", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked","matrix","output"):
        parser.add_argument(key, type=Path)
    replay(parser.parse_args())
