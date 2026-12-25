"""Rebuild controlled starters from qualified references without dispatching authors."""
import argparse
from pathlib import Path
import random

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
PAIRS = [("Conventional", i, "joins", "lookups") for i in (10, 12, 14)]
PAIRS.append(("Cohesive", 14, "fragment", "inline"))


def variant(source, style, stage):
    """Change only the selected acquisition or projection block of the reviewed starter."""
    if style == "inline":
        prefix, helper = source.split("    static RootedCollection<Visit> Visits(")
        body, suffix = helper.split("    }\n", 1)
        statements = body.split("    {\n")[1].replace("return stops.", "var visits = stops.")
        return prefix.replace("        var visits = Visits(loads, customer);\n", statements) + suffix
    if style != "lookups":
        return source
    block = (HERE / "lookups.cs.txt").read_text()
    if stage == 10:
        # Until assignments arrive, retain the existing optional equipment joins.
        block = block.replace("        await using var command", """        Dictionary<string, string?> primary = [];
        await using var command""").replace("l.customer_id\n            from loads l where", """l.customer_id,t.name
            from loads l left join equipment e on e.id=l.equipment_id
            left join equipment_types t on t.id=e.type_id where""").replace(
            "                roots.Add", """                primary[rows.GetString(0)] = rows[4] as string;
                roots.Add""")
    return source[:source.index("        const string roots =")] + block + source[source.index("        var owners = loads.Select"):]


def plan():
    """Randomize matched pair order and reverse treatment order on the second repeat."""
    rng = random.Random(166300)
    pairs = PAIRS.copy()
    rng.shuffle(pairs)
    order = {}
    for arm, stage, first, second in pairs:
        styles = [first, second]
        rng.shuffle(styles)
        order[arm, stage] = styles
    for trial in (1, 2):
        rng.shuffle(pairs)
        for arm, stage, _, _ in pairs:
            for style in order[arm, stage][::1 if trial == 1 else -1]:
                yield dict(name=f"gpt-{arm}-{style}-{stage}-{trial}", provider="gpt", arm=arm,
                           stage=stage, previous=None, style=style, trial=trial)


def rebuild(matrix, output):
    """Refuse drift in the qualification, assignment order, starter bytes or treatments."""
    manifest = read_json(HERE / "manifest.json")
    if manifest["qualification"] != sha(matrix / "report.json") or manifest["schedule"] != list(plan()):
        raise ValueError("Unexpected qualification or schedule")
    output.mkdir()
    for arm, stage, first, second in PAIRS:
        reviewed = matrix / f"{arm.lower()}{stage - 1}" / "references" / f"{arm}.cs"
        for style in (first, second):
            key = f"{arm}{stage}-{style}"
            control = manifest["controls"][key]
            path = output / (key + ".cs")
            if sha(reviewed) != control["original"]:
                raise ValueError(f"Changed reference for {key}")
            path.write_text(variant(reviewed.read_text(), style, stage))
            if sha(path) != control["source"]:
                raise ValueError(f"Changed starter for {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.output)
