"""Prepare read-only code review packets for the matched Load Search chains."""
from pathlib import Path

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
ARMS = ("Conventional", "Cohesive")


def plan():
    """Alternate arm and checkpoint order while preserving four original trial pairs."""
    for trial in range(1, 5):
        for stage in ((11, 12) if trial % 2 else (12, 11)):
            for arm in (ARMS if (stage + trial) % 2 else ARMS[::-1]):
                yield dict(name=f"gpt-{arm}-review-{stage}-{trial}", arm=arm, stage=stage, trial=trial)


def prompt(stage):
    """Keep prompts identical within each checkpoint, changing only the available stop semantics."""
    if stage == 11:
        visibility = "All listed stops are ordinary stops."
        events = ("l. Move g1 from G to B without changing its other fields.\n"
                  "m. Delete a1 while retaining a2.")
    elif stage == 12:
        visibility = "Stops g1 and h1 have Cancelled=true. All others have Cancelled=false."
        events = ("l. Move g1 from G to B while leaving it cancelled.\n"
                  "m. Move a1 from A to B and cancel it in the same change, while retaining a2.")
    else:
        raise ValueError(stage)
    return (HERE / "questions.md").read_text().format(visibility=visibility, events=events)


def source(matched, slot):
    """Check the sealed application and require a complete primary or documented diagnostic pass."""
    chains = matched / "chains"
    name = "gpt-{arm}-cumulative-{stage}-{trial}".format(**slot)
    rows = read_json(chains / "results/results.json")["runs"]
    row, = [r for r in rows if r["name"] == name]
    path = chains / "results" / (name + ".cs")
    if sha(path) != row["source"]:
        raise ValueError(name)
    if row["kind"] == "unsupported" and name == "gpt-Conventional-cumulative-12-1":
        row, = read_json(chains / "alias12.json")["runs"]
    if (row["name"] != name or row["source"] != sha(path) or row["kind"] != "passed"
            or not row["reopened"] or row["passed"] != {11: 28, 12: 31}[slot["stage"]]):
        raise ValueError(f"Unqualified checkpoint {name}")
    return path
