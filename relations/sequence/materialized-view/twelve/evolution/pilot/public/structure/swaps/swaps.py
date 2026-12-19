"""Cross three reviewed component substitutions on each untouched cumulative GPT starter."""
from pathlib import Path
import random

from cohesive_evals.evidence import read_json, sha
from helpers import STAGES, section

STYLES = ("original", "reader", "owners", "publication", "reader_owners",
          "reader_publication", "owners_publication", "reader_owners_publication")
APPLY = "    public async Task ApplyAsync"
REPLACE = "    async Task Replace("
READ = "    async Task<List<T>> ReadRelated"
NAMES = "    async Task<Dictionary<string, string>> Names"
DERIVED = "    // Resolve changes whose effective keys"
UNITS = "    protected sealed record PrimaryUnit"


def plan():
    """Shuffle within each stage, reversing the component order in the second trial."""
    rng = random.Random(166302)
    orders = {s: rng.sample(STYLES, len(STYLES)) for s in STAGES}
    for trial in (1, 2):
        for stage in rng.sample(STAGES, len(STAGES)):
            styles = orders[stage] if trial == 1 else reversed(orders[stage])
            for style in styles:
                yield dict(name=f"gpt-Conventional-{style}-{stage}-{trial}", provider="gpt",
                           arm="Conventional", stage=stage, previous=None, style=style, trial=trial)


def forward(gpt, reviewed, stage, keep_alias):
    """Use the reviewed acquisition and projection with the original document write tail."""
    read = section(reviewed, "    protected async Task<T[]> Read", "    protected " + NAMES.strip())
    if stage >= 12 and keep_alias:
        read += section(gpt, "    readonly record struct AliasPair", "    async Task<Dictionary<AliasPair")
    shared = section(gpt, NAMES, "    static string? OptionalText")
    helpers = section(reviewed, "    async Task<ILookup<string, Visit>> ReadVisits", "    async Task Save<")
    if stage >= 12:
        helpers += section(reviewed, "    protected sealed record VisitRow", DERIVED)
        helpers += reviewed[reviewed.index(UNITS):reviewed.rindex("\n}")].rstrip() + "\n\n"
    # The donor passes the projected enumerable directly to Save. Retain the GPT local instead.
    body = section(reviewed, REPLACE, "    async Task<ILookup<string, Visit>> ReadVisits")
    body = body.replace("await Save(scope, ids, loads.Select(", "var documents = loads.Select(")
    head, _ = body.split("        )));\n    }")
    tail = gpt[gpt.index('        await Execute("delete from documents'):]
    return read.replace("    protected ", "    ") + shared + helpers.replace("    protected ", "    ") + head + "        ));\n" + tail


def compose(gpt, reviewed, stage, style):
    """Keep the GPT class, shared primitives and storage path fixed for every combination."""
    if style not in STYLES or stage not in STAGES:
        raise ValueError((stage, style))
    choices = style.split("_")
    code = gpt
    if "publication" in choices:
        init = section(reviewed, "    public Task InitializeAsync", "    public async Task BackfillAsync")
        code = code.replace(section(gpt, "    public async Task InitializeAsync", "    async Task Execute("),
                            init.replace("TResult", "Document"))
        backfill = "    public async Task BackfillAsync"
        code = code.replace(section(gpt, backfill, APPLY), section(reviewed, backfill, APPLY))
    if "owners" in choices:
        owners = section(reviewed, APPLY, REPLACE)
        if stage >= 12:
            owners += section(reviewed, DERIVED, UNITS).replace("    protected ", "    ")
        code = code.replace(section(gpt, APPLY, READ), owners)
    if "reader" in choices:
        code = code[:code.index(READ)] + forward(gpt, reviewed, stage, "owners" not in choices)
    if stage >= 12 and ("reader" in choices or "owners" in choices):
        # The reviewed visit and reverse queries share this one cancellation predicate.
        visible = section(reviewed, "    const string Visible", "    protected sealed record VisitRow")
        code = code.replace(APPLY, visible + "\n" + APPLY)
    return code


def rebuild(matrix, output):
    """Verify both archived parents, regenerate every control, and reject source drift."""
    from helpers import rebuild as prior_controls

    folder = Path(__file__).resolve().parent
    public = folder.parent.parent
    study = read_json(folder / "manifest.json")
    if study["schedule"] != list(plan()) or study["parent"] != sha(public / "manifest.json"):
        raise ValueError("Schedule or parent mismatch")
    if study["qualification"] != sha(matrix / "report.json"):
        raise ValueError("Qualification mismatch")
    output.mkdir()
    prior_controls(matrix, output / "prior")
    for stage in STAGES:
        original = public / "results" / f"gpt-Conventional-cumulative-{stage-1}.cs"
        reviewed = output / "prior" / f"Conventional{stage}-reviewed.cs"
        for style in STYLES:
            key = f"Conventional{stage}-{style}"
            path = output / (key + ".cs")
            path.write_text(compose(original.read_text(), reviewed.read_text(), stage, style))
            control = study["controls"][key]
            if sha(original) != control["donor"] or sha(path) != control["source"]:
                raise ValueError(f"Changed control {key}")
            if style == "original" and sha(path) != sha(original):
                raise ValueError(f"Changed cumulative baseline {stage}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rebuild(args.matrix, args.output)
