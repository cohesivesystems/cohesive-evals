"""Tabulate the two helper effects within stage, trial and the other helper setting."""
from pathlib import Path

from cohesive_evals.evidence import read_json, sha

HERE = Path(__file__).resolve().parent
STYLES = ("reviewed", "owners", "publication", "both")
CONTRASTS = {
    "owners": (("reviewed", "owners"), ("publication", "both")),
    "publication": (("reviewed", "publication"), ("owners", "both")),
    "combined": (("reviewed", "both"),),
}


def load(folder, styles=STYLES, stages=(10, 12, 14)):
    """Reject incomplete or mismatched grades before comparing effort across starters."""
    manifest = read_json(folder / "manifest.json")
    grades = read_json(folder / "results/results.json")
    if grades["manifest"] != sha(folder / "manifest.json"):
        raise ValueError("Mismatched schedule")
    blocks = {}
    for entry, row in zip(manifest["schedule"], grades["runs"], strict=True):
        stage, style, trial = entry["stage"], entry["style"], entry["trial"]
        name = entry["name"]
        control = manifest["controls"][f"Conventional{stage}-{style}"]
        if (row["name"] != name or row["initial"] != control["source"]
                or row["source"] != sha(folder / "results" / (name + ".cs"))
                or row["charged"] != row["uncached"] + row["output"]):
            raise ValueError(f"Invalid record for {name}")
        block = blocks.setdefault((stage, trial), {})
        if style in block:
            raise ValueError(f"Duplicate trial for {name}")
        block[style] = dict(row, edits=row["added"] + row["removed"])
    if (set(blocks) != {(s, t) for s in stages for t in (1, 2)}
            or any(set(b) != set(styles) for b in blocks.values())):
        raise ValueError("Incomplete experiment")
    return blocks


def contrast(blocks, factor, passed_only=False):
    """Compare each matched pair. Keep non-passing submissions in the main estimate."""
    pairs = [(block[a], block[b]) for block in blocks for a, b in CONTRASTS[factor]]
    if passed_only:
        pairs = [(a, b) for a, b in pairs if a["kind"] == b["kind"] == "passed"]
    old = sum(a["charged"] for a, _ in pairs)
    new = sum(b["charged"] for _, b in pairs)
    wins = sum(b["charged"] < a["charged"] for a, b in pairs)
    return old, new, wins, len(pairs)


def main():
    """Print totals, matched token savings and departures from additive effects."""
    blocks = load(HERE)
    print("Stage, trial, reviewed, owners, publication, both, interaction (charged tokens)")
    for key, block in sorted(blocks.items()):
        a, b, c, d = (block[style]["charged"] for style in STYLES)
        print(*key, a, b, c, d, d - b - c + a)
    for stage in (10, 12, 14, None):
        group = [b for (s, _), b in blocks.items() if stage is None or stage == s]
        print(stage or "All", "passes, charged, uncached, output, edits, commands")
        for style in STYLES:
            rows = [b[style] for b in group]
            metrics = ("charged", "uncached", "output", "edits", "commands")
            print(style, sum(r["kind"] == "passed" for r in rows),
                  *(sum(r[k] for r in rows) for k in metrics))
        print("Factor, without, with, cheaper, pairs, same metrics for primary passes only")
        for factor in CONTRASTS:
            print(factor, *contrast(group, factor), *contrast(group, factor, passed_only=True))


if __name__ == "__main__":
    main()
