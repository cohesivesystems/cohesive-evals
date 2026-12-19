"""Compare cumulative pairs with reviewed starts under the same guide and task packets."""
from pathlib import Path

from broad import STAGES, plan as reviewed_plan
from chains import plan
from cohesive_evals.evidence import read_json, sha
from compare import pairs, report, summarize
from summary import verification

HERE = Path(__file__).resolve().parent


def compare(folder, reviewed):
    """Validate both archives and report the two arms separately for each stage and trial."""
    manifest = read_json(folder / "manifest.json")
    previous = read_json(reviewed / "manifest.json")
    if manifest["reviewed"] != sha(reviewed / "manifest.json") or any(
        manifest[k] != previous[k] for k in ("guide", "parent", "qualification")
    ):
        raise ValueError("Different reviewed cohort or evaluation inputs")
    for arm, digest in manifest["starts"].items():
        if digest != previous["controls"][f"{arm}8-matched"]["source"]:
            raise ValueError("Different reviewed initial source")
    groups = pairs(folder, list(plan()))
    baseline = pairs(reviewed, list(reviewed_plan()))
    report(groups, STAGES)
    verification(groups.values(), folder)
    print("stage reviewed_C# reviewed_SDK cumulative_C# cumulative_SDK edited_C# edited_SDK")
    for stage in STAGES:
        keys = [(stage, trial) for trial in range(1, 5)]
        print(stage, *(sum(data[k][arm][metric] for k in keys) for data, metric in
                       ((baseline, "charged"), (groups, "charged"), (groups, "edits")) for arm in (0, 1)))
    print("trial conventional cohesive conventional_final_LOC cohesive_final_LOC")
    for trial in range(1, 5):
        chain = [groups[stage, trial] for stage in STAGES]
        print(trial, *(sum(r["charged"] for r in arm) for arm in zip(*chain, strict=True)),
              *(r["submissionLOC"] for r in chain[-1]))
    print("Inherited changes only")
    summarize([rows for (stage, trial), rows in groups.items() if stage > 8])


if __name__ == "__main__":
    compare(HERE, HERE.parent / "broad")
