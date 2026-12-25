"""Build isolated review workspaces and seal prompts separately from the hidden answer key."""
import argparse
from pathlib import Path
import shutil

from baseline import apply_guide
from budget import CALIBRATION
from cohesive_evals.evidence import dump, read_json, sha
from evolution.qualify import stage_source
from study import HERE, plan, prompt, source
from turn import files, verify


def prepare(matched, locked, output):
    """Check source, schema, and contract provenance, exposing only the intended read-only files."""
    parent = verify(locked)
    evolution = matched.parents[3]
    schedule = list(plan())
    packets = {}
    for slot in schedule:
        name, arm, stage = slot["name"], slot["arm"], slot["stage"]
        work = output / name / "work"
        work.mkdir(parents=True)
        shutil.copyfile(source(matched, slot), work / "Search.cs")
        for filename in ("Contract.cs", "SchemaChanges.cs"):
            path = work / filename
            path.write_text(stage_source(evolution / filename, stage))
            for stack in ("Cohesive", "Conventional"):
                if sha(path) != parent["packets"][stack + str(stage)]["work/" + filename]:
                    raise ValueError("Historical contract mismatch")
        apply_guide(matched, work, arm)
        question = work.parent / "prompt.md"
        question.write_text(CALIBRATION.prompt(prompt(stage)))
        packets[name] = dict(files=files(work), prompt=sha(question))
    dump(output / "manifest.json", dict(schedule=schedule, packets=packets, model=parent["models"]["gpt"],
         image=parent["image"], binary=parent["execServer"], tokens=parent["tokens"], seconds=parent["seconds"],
         cumulative=sha(matched / "chains/results/results.json"),
         sealed={n: sha(HERE / n) for n in ("questions.md", "oracle.py", "score.py", "Fixture.cs.txt", "study.py")}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("matched", "locked", "output"):
        parser.add_argument(name, type=Path)
    options = parser.parse_args()
    prepare(options.matched, options.locked, options.output)
