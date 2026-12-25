"""Build matched page-key controls from the frozen conventional component study."""
from pathlib import Path
import random

from cohesive_evals.evidence import read_json, sha

READERS = ("gpt", "reviewed", "keys")
SETTINGS = ("base", "owners", "publication", "owners_publication")
STYLES = tuple(f"{r}_{s}" for r in READERS for s in SETTINGS)
STAGES = (12, 14)


def plan():
    """Shuffle blocks and reader order, reversing within each triple on the repeat."""
    rng = random.Random(166303)
    blocks = [(stage, setting) for stage in STAGES for setting in SETTINGS]
    order = {key: rng.sample(READERS, 3) for key in blocks}
    for trial in (1, 2):
        for stage, setting in rng.sample(blocks, len(blocks)):
            readers = order[stage, setting]
            for reader in readers if trial == 1 else reversed(readers):
                style = f"{reader}_{setting}"
                yield dict(name=f"gpt-Conventional-{style}-{stage}-{trial}", provider="gpt",
                           arm="Conventional", stage=stage, previous=None, style=style, trial=trial)


def prior_key(stage, style):
    """Find the preceding GPT or reviewed reader under identical infrastructure."""
    reader, setting = style.split("_", 1)
    suffix = "" if setting == "base" else setting
    if reader != "gpt":
        suffix = "reader_" + suffix if suffix else "reader"
    return f"Conventional{stage}-{suffix or 'original'}"


def pass_visit_keys(source):
    """Pass the matched customer IDs to the visit reader without rejoining loads."""
    edits = [
        ("ReadVisits(string[] owners)", "ReadVisits(string[] owners, IReadOnlyDictionary<string, string?> customers)"),
        ("await Visits(owners)", "await Visits(owners, customers)"),
        ("Visits(IReadOnlyList<string> ids)", "Visits(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string?> customers)"),
        ("s.sequence,s.facility_id,c.id\n            from stops s join loads l on l.id=s.load_id left join customers c on c.id=l.customer_id",
         "s.sequence,s.facility_id\n            from stops s"),
        ("Facility:r.GetString(3), Customer:r[4] as string", "Facility:r.GetString(3), Customer:customers[r.GetString(1)]"),
        ("await ReadVisits(owners);", "await ReadVisits(owners, loads.ToDictionary(l => l.Id, l => l.CustomerId));"),
    ]
    return apply_edits(source, edits)


def pass_keys(source):
    """Add equipment keys when both visit and assignment readers exist."""
    source = pass_visit_keys(source)
    edits = [
        ("string? Carrier, string? Customer)>();", "string? Carrier, string? Customer, string? Equipment)>();"),
        ("select l.id,l.reference,l.carrier_id,l.customer_id\n", "select l.id,l.reference,l.carrier_id,l.customer_id,l.equipment_id\n"),
        ("rows[2] as string, rows[3] as string));", "rows[2] as string, rows[3] as string, rows[4] as string));"),
        ("await Units(owners);", """await Units(owners, roots.Where(l => l.Equipment != null)
            .ToDictionary(l => l.Id, l => l.Equipment!));"""),
        ("Units(IReadOnlyList<string> ids)", "Units(IReadOnlyList<string> ids, IReadOnlyDictionary<string, string> primary)"),
        ("""        // A left join keeps primary keys even for loads without assignments.
        // Limit the assignment source before the join, independently of root count.
""", ""),
        ("""            select l.id,l.equipment_id,a.id,a.equipment_id from loads l left join
              (select * from equipment_assignments where load_id=any($1) limit 101) a on a.load_id=l.id
            where l.id=any($1)""",
         """            select load_id,id,equipment_id from equipment_assignments
            where load_id=any($1) limit 101"""),
        ("        Dictionary<string,string> primary = [];\n", ""),
        ("""                if (rows[1] is string unit) primary[rows.GetString(0)] = unit;
                if (rows[2] is not string id) continue;
""", ""),
        ("new(id, rows.GetString(0), rows.GetString(3))", "new(rows.GetString(1), rows.GetString(0), rows.GetString(2))"),
    ]
    return apply_edits(source, edits)


def apply_edits(source, edits):
    """Apply the targeted substitutions only to unambiguous reviewed source blocks."""
    for old, new in edits:
        if source.count(old) != 1:
            raise ValueError(f"Unexpected occurrence count for {old}")
        source = source.replace(old, new)
    return source


def build(folder, prior, stage, style):
    """Reject drift in the input and apply the page-key treatment only to its assigned arm."""
    key = prior_key(stage, style)
    path = folder / (key + ".cs")
    if sha(path) != prior["controls"][key]["source"]:
        raise ValueError(f"Changed component source {key}")
    text = path.read_text()
    return pass_keys(text) if style.startswith("keys_") else text


def rebuild(matrix, output):
    """Reconstruct prior controls and verify all hashes and the unchanged projection."""
    from swaps import rebuild as prior_controls

    folder = Path(__file__).resolve().parent
    manifest = read_json(folder / "manifest.json")
    prior = folder.parent / "swaps/manifest.json"
    if manifest["components"] != sha(prior) or manifest["schedule"] != list(plan()):
        raise ValueError("Unexpected component study or schedule")
    output.mkdir()
    prior_controls(matrix, output / "prior")
    for stage in STAGES:
        for style in STYLES:
            key = f"Conventional{stage}-{style}"
            text = build(output / "prior", read_json(prior), stage, style)
            path = output / (key + ".cs")
            path.write_text(text)
            if sha(path) != manifest["controls"][key]["source"]:
                raise ValueError(f"Changed starter {key}")
            if style.startswith("keys_"):
                base = output / "prior" / (prior_key(stage, style) + ".cs")
                marker = "        var documents = loads.Select("
                if text[text.index(marker):] != base.read_text()[base.read_text().index(marker):]:
                    raise ValueError(f"Changed projection {key}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.output)
