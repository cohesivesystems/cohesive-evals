"""Rebuild independent, stage-appropriate reviewed starters for the seven-task GPT comparison."""
from pathlib import Path

from cohesive_evals.evidence import read_json, sha
from controls import variant
from matched import ARMS, plan as matched_plan, starter as reviewed
from page_keys import pass_visit_keys

STAGES = tuple(range(8, 15))


def plan():
    """Shuffle task blocks and alternate the first arm across four trials."""
    yield from matched_plan(STAGES)


def starter(matrix, arm, stage):
    """Use only the relationships available in the preceding reviewed solution."""
    if arm == "Cohesive" or stage >= 12:
        return reviewed(matrix, arm, stage)
    key = f"conventional{stage - 1}"
    path = matrix / key / "references/Conventional.cs"
    if sha(path) != read_json(matrix / "report.json")["conditions"]["cases"][key]["source"]:
        raise ValueError(f"Changed starter {key}")
    source = path.read_text()
    if stage < 10:
        return source
    # Stages 9 and 10 both predate the additional equipment path.
    source = variant(source, "lookups", 10)
    return pass_visit_keys(source) if stage == 11 else source


def rebuild(matrix, locked, sdk, output):
    """Recover all fourteen reviewed inputs and the exact guide, rejecting version drift."""
    folder = Path(__file__).resolve().parent
    study = read_json(folder / "manifest.json")
    if study["qualification"] != sha(matrix / "report.json") or study["parent"] != sha(locked / "manifest.json"):
        raise ValueError("Changed qualification or packet parent")
    if study["schedule"] != list(plan()):
        raise ValueError("Unexpected assignment order")
    parent = read_json(locked / "manifest.json")
    docs = (sdk / "src/Cohesive.Relations/rooted-view.md").read_text()
    preview = docs[docs.index("## Verify a compiled relation offline"):docs.index("## Apply a batch of changes")]
    output.mkdir()
    for stage in STAGES:
        old = locked / f"Cohesive{stage}/work/SDK.md"
        if sha(old) != parent["packets"][f"Cohesive{stage}"]["work/SDK.md"]:
            raise ValueError("Changed baseline guide")
        guide = output / "SDK.md"
        text = old.read_text()
        guide.write_text(preview + text[text.index("## Project a record or initialize a DTO"):])
        if sha(guide) != study["guide"]:
            raise ValueError("Changed SDK guidance")
        for arm in ARMS:
            key = f"{arm}{stage}-matched"
            path = output / (key + ".cs")
            path.write_text(starter(matrix, arm, stage))
            control = study["controls"][key]
            if (sha(path) != control["source"] or
                    control["original"] != parent["packets"][f"{arm}{stage}"]["work/Search.cs"]):
                raise ValueError(f"Changed starter {key}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("matrix", "locked", "sdk", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.locked, args.sdk, args.output)
