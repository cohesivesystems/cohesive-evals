"""Measure factorial changes in GPT usage on the full conventional starter."""
from itertools import combinations
from pathlib import Path

from effects import load
from swaps import STAGES, STYLES

HERE = Path(__file__).resolve().parent
FACTORS = ("reader", "owners", "publication")


def style(parts):
    """Map a subset of reviewed components to the archived condition name."""
    return "_".join(factor for factor in FACTORS if factor in parts) or "original"


def compare(blocks, factor, primary=False, measure="charged"):
    """Match within stage and repeat, leaving the other two component choices unchanged."""
    pairs = []
    for block in blocks:
        for key, baseline in block.items():
            parts = set(key.split("_"))
            if factor in parts:
                continue
            swapped = block[style(parts | {factor})]
            if not primary or baseline["kind"] == swapped["kind"] == "passed":
                pairs.append((baseline[measure], swapped[measure]))
    return (sum(a for a, _ in pairs), sum(b for _, b in pairs),
            sum(b < a for a, b in pairs), len(pairs))


def differences(block, factors):
    """Return one finite difference per setting of the unselected components."""
    remaining = set(FACTORS) - set(factors)
    for key in STYLES:
        fixed = set(key.split("_")) - {"original"}
        if not fixed <= remaining:
            continue
        delta = 0
        for size in range(len(factors) + 1):
            for subset in combinations(factors, size):
                sign = (-1) ** (len(factors) - size)
                delta += sign * block[style(fixed.union(subset))]["charged"]
        yield delta


def summarize(blocks):
    """Show both single swaps and all conditional contrasts, retaining failed attempts."""
    print("condition, passes, charged, uncached, output, lines changed, commands")
    for key in STYLES:
        rows = [b[key] for b in blocks]
        print(key, sum(r["kind"] == "passed" for r in rows),
              *(sum(r[k] for r in rows) for k in ("charged", "uncached", "output", "edits", "commands")))
    print("factor, GPT total, reviewed total, cheaper pairs, pairs, then primary passes only")
    for factor in FACTORS:
        print(factor, *compare(blocks, factor), *compare(blocks, factor, primary=True))
    print("Sensitivity excluding the first reported uncached input, all attempts")
    for factor in FACTORS:
        print(factor, *compare(blocks, factor, measure="later"))
    print("interaction, mean token difference, negative differences, comparisons")
    for factors in [*combinations(FACTORS, 2), FACTORS]:
        deltas = [d for b in blocks for d in differences(b, factors)]
        print(style(factors), round(sum(deltas) / len(deltas), 1), sum(d < 0 for d in deltas), len(deltas))


def main():
    """Report the matched design by stage and combined, plus all trial token counts."""
    blocks = load(HERE, STYLES)
    for block in blocks.values():
        for row in block.values():
            row["later"] = row["charged"] - row["openingUncached"]
    print("stage trial", *STYLES)
    for key, block in sorted(blocks.items()):
        print(*key, *(block[k]["charged"] for k in STYLES))
    for stage in STAGES:
        print("Stage", stage)
        summarize([blocks[stage, trial] for trial in (1, 2)])
    print("All stages")
    summarize(list(blocks.values()))


if __name__ == "__main__":
    main()
