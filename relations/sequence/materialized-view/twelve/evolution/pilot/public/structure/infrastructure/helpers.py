"""Generate a balanced study of inherited helpers from the archived conventional sources."""
import argparse
from pathlib import Path
import random

from controls import variant
from cohesive_evals.evidence import read_json, sha

STAGES = (10, 12, 14)
STYLES = ("reviewed", "owners", "publication", "both")


def section(source, start, end):
    """Extract a bounded C# block, failing if the delimiters have drifted."""
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def transplant(source, inherited, style, stage):
    """Cross owner routing with publication while retaining the separate forward readers."""
    apply = "    public async Task ApplyAsync"
    if style in ("publication", "both"):
        setup = section(inherited, "    public async Task InitializeAsync", "    async Task<string[]> Keys")
        backfill = section(inherited, "    public async Task BackfillAsync", apply)
        # Keep the generic store signature and existing Keys helper.
        source = source.replace(section(source, "    public Task InitializeAsync", apply),
                                setup.replace("Document", "TResult") + backfill)
    if style in ("owners", "both"):
        owners = section(inherited, apply, "    async Task<List<T>> ReadRelated")
        if stage >= 12:
            owners += section(inherited, "    readonly record struct AliasPair", "    async Task<Dictionary<AliasPair")
            derived = section(source, "    // Resolve changes whose effective keys",
                              "    protected sealed record PrimaryUnit")
            source = source.replace(derived, "")
        if stage == 14:
            owners += section(inherited, "    static string[] DistinctKeys", "    static string? OptionalText")
        source = source.replace(section(source, apply, "    async Task Replace("), owners)
    elif stage >= 12:
        # The original observer accepts cursor-first queries. The written task requires key first.
        old = section(source, "    protected async Task<bool> RefreshDerived", "    protected sealed record PrimaryUnit")
        adjusted = old.replace("$3", "$1").replace("root>$1 order by root limit $2", "root>$2 order by root limit $3")
        adjusted = adjusted.replace("[cursor, size, .. args]", "[args[0], cursor, size, .. args.Skip(1)]")
        source = source.replace(old, adjusted)
    return source


def plan():
    """Block by stage, shuffle launch order and reverse each quartet on repeat."""
    rng = random.Random(166301)
    order = {stage: rng.sample(STYLES, len(STYLES)) for stage in STAGES}
    for trial in (1, 2):
        for stage in rng.sample(STAGES, len(STAGES)):
            styles = order[stage] if trial == 1 else reversed(order[stage])
            for style in styles:
                yield dict(name=f"gpt-Conventional-{style}-{stage}-{trial}", provider="gpt",
                           arm="Conventional", stage=stage, previous=None, style=style, trial=trial)


def readers(source):
    """Return fixed forward acquisition, projection, save and reader blocks for equality checks."""
    common = source[source.index("    async Task Replace("):]
    if "    // Resolve changes" in common:
        common = common[:common.index("    // Resolve changes")]
    units = "    protected sealed record PrimaryUnit"
    if units in source and units not in common:
        common += source[source.index(units):]
    return common


def rebuild(matrix, output):
    """Recreate starters and check both ancestry and byte-identical reader code by stage."""
    folder = Path(__file__).resolve().parent
    public = folder.parent.parent
    study = read_json(folder / "manifest.json")
    earlier = read_json(folder.parent / "manifest.json")
    if study["parent"] != sha(public / "manifest.json") or study["qualification"] != sha(matrix / "report.json"):
        raise ValueError("Unexpected pilot or reference matrix")
    if list(plan()) != study["schedule"]:
        raise ValueError("Unexpected schedule")
    output.mkdir()
    for stage in STAGES:
        original = matrix / f"conventional{stage-1}/references/Conventional.cs"
        donor = public / "results" / f"gpt-Conventional-cumulative-{stage-1}.cs"
        source = variant(original.read_text(), "lookups", stage)
        baseline = output / f"Conventional{stage}-lookups.cs"
        baseline.write_text(source)
        if sha(baseline) != earlier["controls"][baseline.stem]["source"]:
            raise ValueError("Separate reader drift")
        for style in STYLES:
            key = f"Conventional{stage}-{style}"
            control = study["controls"][key]
            if sha(original) != control["original"] or sha(donor) != control["donor"]:
                raise ValueError(f"Unexpected source for {key}")
            result = transplant(source, donor.read_text(), style, stage)
            path = output / (key + ".cs")
            path.write_text(result)
            if sha(path) != control["source"] or readers(result) != readers(source):
                raise ValueError(f"Drift in {key}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.output)
