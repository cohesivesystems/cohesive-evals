"""Generate independent GPT pairs from reviewed Load Search starters and page keys."""
from pathlib import Path
import random

from cohesive_evals.evidence import read_json, sha
from target_check import solution

STAGES = (12, 13, 14)
ARMS = ("Conventional", "Cohesive")


def plan(stages=STAGES):
    """Balance dispatch order within stage and shuffle the three tasks in each trial."""
    rng = random.Random(166304)
    stages = list(stages)
    first = {stage: rng.randrange(2) for stage in stages}
    for trial in range(1, 5):
        rng.shuffle(stages)
        for stage in stages:
            order = ARMS if (trial + first[stage]) % 2 else ARMS[::-1]
            for arm in order:
                yield dict(name=f"gpt-{arm}-matched-{stage}-{trial}", provider="gpt",
                           arm=arm, stage=stage, previous=None, style="matched", trial=trial)


def starter(matrix, arm, stage):
    """Modify only the conventional reference and reject changes to its document mapping."""
    prior = stage - 1
    key = f"{arm.lower()}{prior}"
    path = matrix / key / "references" / f"{arm}.cs"
    if sha(path) != read_json(matrix / "report.json")["conditions"]["cases"][key]["source"]:
        raise ValueError(f"Unexpected reference {key}")
    original = path.read_text()
    if arm == "Cohesive":
        return original
    updated = solution(matrix, prior)
    marker = "        await Save(scope, ids, loads.Select(l => new Document("
    if original.split(marker)[1].split(")));")[0] != updated.split(marker)[1].split(")));")[0]:
        raise ValueError(f"Changed projection {key}")
    return updated


def rebuild(matrix, output):
    """Reconstruct the six independent inputs and verify their source hashes."""
    manifest = read_json(Path(__file__).with_name("manifest.json"))
    if manifest["schedule"] != list(plan()) or manifest["qualification"] != sha(matrix / "report.json"):
        raise ValueError("Changed schedule or qualification")
    output.mkdir()
    for stage in STAGES:
        for arm in ARMS:
            key = f"{arm}{stage}-matched"
            path = output / (key + ".cs")
            path.write_text(starter(matrix, arm, stage))
            if sha(path) != manifest["controls"][key]["source"]:
                raise ValueError(f"Changed starter {key}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.output)
