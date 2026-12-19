"""Seal symptom-only packets after verifying actual control failures on both stores."""
import argparse
from pathlib import Path
from prepare_defects import barrier, prepare
from symptoms import inputs, mutate, prompt, schedule

HERE = Path(__file__).resolve().parent


def classify(folder, slot, grade):
    """Require the masked pair and both partial repairs to expose the intended symptoms."""
    kind = slot["kind"]
    if kind == "equipment":
        verdict = grade.get("verdicts", {})
        if (grade["kind"] != "behavior" or verdict.get("failed") != "EV-11-3"
                or verdict.get("reason") != "affected roots expected [B,D] got [D]"):
            raise ValueError(slot["name"])
        return "incorrect behavior"
    observed = {"alias": "move", "alias-both": "precedence", "equipment-both": "identity"}
    return barrier(folder, dict(slot, kind=observed.get(kind, kind)), grade)


def render(slot):
    """Render one unconfirmed incident without disclosing its fault count."""
    return prompt(slot, (HERE/"incidents/diagnosis.md").read_text())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "controls", "output"):
        parser.add_argument(key, type=Path)
    prepare(parser.parse_args(), cases=inputs, plan=schedule, mutation=mutate, classify=classify,
            render=render, sealed=("incidents/diagnosis.md", "repair.md", "symptoms.py",
                                   "design.py", "seeds.py", "session.py", "prepare_incidents.py"))
