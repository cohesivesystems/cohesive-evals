"""Compare missing lines by source region across archived conventional submissions."""
from collections import Counter
from pathlib import Path

from helpers import section


def lines(text):
    """Ignore indentation, empty lines, braces and standalone comments."""
    return Counter(line for raw in text.splitlines()
                   if (line := raw.strip()) not in ("", "{", "}", "};") and not line.startswith("//"))


def changed(starter, submission):
    """Count unique starter lines absent anywhere in the answer, excluding ambiguous duplicates."""
    apply = "    public async Task ApplyAsync"
    if "    async Task<List<T>> ReadRelated" in starter:
        regions = {
            "publication": section(starter, "    public async Task InitializeAsync", "    async Task<string[]> Keys")
                           + section(starter, "    public async Task BackfillAsync", apply),
            "owners": section(starter, apply, "    async Task<List<T>> ReadRelated"),
        }
    else:
        setup = "    public async Task InitializeAsync" if "    public async Task InitializeAsync" in starter else "    public Task InitializeAsync"
        regions = {
            "publication": section(starter, setup, apply),
            "owners": section(starter, apply, "    async Task Replace("),
        }
    if "    protected async Task<bool> RefreshDerived" in starter:
        regions["owners"] += section(starter, "    protected async Task<bool> RefreshDerived",
                                     "    protected sealed record PrimaryUnit")
    missing = {line for line, count in lines(starter).items() if count == 1} - set(lines(submission))
    return {name: len(missing.intersection(lines(body))) for name, body in regions.items()}


if __name__ == "__main__":
    import argparse
    from cohesive_evals.evidence import read_json, sha

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rebuilt", type=Path)
    args = parser.parse_args()
    archive = Path(__file__).resolve().parent.parent / "results"
    for row in read_json(archive / "results.json")["runs"]:
        _, arm, style, stage, trial = row["name"].split("-")
        if style != "lookups":
            continue
        initial = args.rebuilt / f"{arm}{stage}-lookups.cs"
        answer = archive / (row["name"] + ".cs")
        if sha(initial) != row["initial"] or sha(answer) != row["source"]:
            raise ValueError("Changed source")
        print(stage, trial, changed(initial.read_text(), answer.read_text()))

    public = archive.parent.parent / "results"
    for row in read_json(public / "results.json")["runs"]:
        name = row["name"]
        if not name.startswith("gpt-Conventional-cumulative-"):
            continue
        stage = int(name.split("-")[-1])
        if stage not in (10, 12, 14):
            continue
        initial = public / f"gpt-Conventional-cumulative-{stage-1}.cs"
        answer = public / (name + ".cs")
        if sha(initial) != row["initial"] or sha(answer) != row["source"]:
            raise ValueError("Changed cumulative source")
        print(stage, "own", changed(initial.read_text(), answer.read_text()))

    study = Path(__file__).resolve().parent
    grades = study / "results/results.json"
    for row in read_json(grades)["runs"]:
        _, arm, style, stage, trial = row["name"].split("-")
        initial = args.rebuilt / f"{arm}{stage}-{style}.cs"
        answer = study / "results" / (row["name"] + ".cs")
        if sha(initial) != row["initial"] or sha(answer) != row["source"]:
            raise ValueError("Changed helper study source")
        print(stage, trial, style, changed(initial.read_text(), answer.read_text()))
