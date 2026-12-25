"""Report matched page-key comparisons without pooling unmatched tasks or dropping failures."""
from pathlib import Path

from cohesive_evals.evidence import sha
from effects import load
from page_keys import READERS, SETTINGS, STAGES, STYLES

HERE = Path(__file__).resolve().parent


def triples(blocks):
    """Group all three alternatives by stage, repeat and identical owner/publication code."""
    for (stage, trial), block in sorted(blocks.items()):
        for setting in SETTINGS:
            rows = [block[f"{reader}_{setting}"] for reader in READERS]
            yield (stage, trial, setting), rows


def summarize(group):
    """Print total costs, paired directions and residual differences from the GPT reader."""
    print("reader passes charged uncached output changed_lines commands")
    for reader, rows in zip(READERS, zip(*group, strict=True), strict=True):
        print(reader, sum(r["kind"] == "passed" for r in rows),
              *(sum(r[k] for r in rows) for k in ("charged", "uncached", "output", "edits", "commands")))
    print("metric GPT reviewed keys saved_vs_reviewed remaining_vs_GPT keys_cheaper_than_reviewed keys_cheaper_than_GPT")
    for metric in ("charged", "later", "output", "edits"):
        values = [[r[metric] for r in rows] for rows in group]
        gpt, reviewed, keys = map(sum, zip(*values, strict=True))
        print(metric, gpt, reviewed, keys, reviewed-keys, keys-gpt,
              sum(c < b for a, b, c in values), sum(c < a for a, b, c in values))


def compare_calls(groups, starters):
    """Check helper names and arguments, allowing a new receiver and whitespace changes."""
    print("stage reader submissions units_retained visits_retained both_retained")
    for stage in STAGES:
        for index, reader in enumerate(READERS):
            if reader == "gpt":
                continue
            retained = []
            for (task, trial, setting), rows in groups.items():
                if task != stage:
                    continue
                row = rows[index]
                source = starters / f"Conventional{stage}-{reader}_{setting}.cs"
                if sha(source) != row["initial"]:
                    raise ValueError(f"Wrong starter for {row['name']}")
                before = source.read_text()
                after = (HERE / "results" / (row["name"] + ".cs")).read_text()
                calls = []
                for marker in ("await Units(", "await ReadVisits("):
                    if before.count(marker) != 1:
                        raise ValueError(f"Ambiguous call in {source}")
                    start = before.index(marker)
                    call = before[start + len("await "):before.index(";", start) + 1]
                    calls.append(" ".join(call.split()) in " ".join(after.split()))
                retained.append(calls)
            print(stage, reader, len(retained), *map(sum, zip(*retained, strict=True)),
                  sum(all(pair) for pair in retained))


def main():
    """Check the archive, then show primary totals and complete successful triples."""
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--starters", type=Path, help="Regenerated controls for call retention counts")
    args = parser.parse_args()
    blocks = load(HERE, STYLES, STAGES)
    groups = dict(triples(blocks))
    if args.starters:
        compare_calls(groups, args.starters)
    print("stage repeat setting GPT reviewed keys")
    for key, rows in groups.items():
        for row in rows:
            row["later"] = row["charged"] - row["openingUncached"]
        print(*key, *(r["charged"] for r in rows))
    for stage in STAGES:
        print("Stage", stage)
        summarize([v for k, v in groups.items() if k[0] == stage])
    for repeat in (1, 2):
        print("Trial", repeat)
        summarize([v for k, v in groups.items() if k[1] == repeat])
    print("All scheduled")
    summarize(list(groups.values()))
    passed = [rows for rows in groups.values() if all(r["kind"] == "passed" for r in rows)]
    if passed and len(passed) < len(groups):
        print("All three passed", len(passed))
        summarize(passed)


if __name__ == "__main__":
    main()
