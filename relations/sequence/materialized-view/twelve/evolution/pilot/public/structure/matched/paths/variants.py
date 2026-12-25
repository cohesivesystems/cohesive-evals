"""Cross relationship notes and preview.sh on eight fixed cumulative starters."""
from pathlib import Path
from cohesive_evals.evidence import read_json, sha

VARIANTS = ("baseline", "notes", "runner", "both")


def plan():
    """Rotate variants so each wave contains all four conditions per stage."""
    for wave in range(4):
        for stage in (10, 11):
            for trial in range(1, 5):
                style = VARIANTS[(wave + trial + stage) % 4]
                name = f"gpt-Cohesive-{style}-{stage}-{trial}"
                yield dict(name=name, provider="gpt", arm="Cohesive", stage=stage,
                           trial=trial, style=style, previous=None)


def starter(chains, entry):
    """Reject any substitution for the starter actually observed by the cumulative author."""
    stage, trial = entry["stage"], entry["trial"]
    source = chains / "results" / f"gpt-Cohesive-cumulative-{stage-1}-{trial}.cs"
    name = f"gpt-Cohesive-cumulative-{stage}-{trial}"
    rows = read_json(chains / "results/results.json")["runs"]
    record, = [r for r in rows if r["name"] == name]
    if sha(source) != record["initial"]:
        raise ValueError(f"Changed starter for {name}")
    return source


def materials(sdk, guide, output):
    """Extract each treatment independently from the published SDK documentation."""
    doc = (sdk / "src/Cohesive.Relations/rooted-view.md").read_text()
    runner = (sdk / "eng/examples/rooted-preview/preview.sh").read_bytes()
    instructions = doc[doc.index("After `dotnet build`, run your own"):doc.index("### Follow a relationship")]
    notes = doc[doc.index("### Follow a relationship"):doc.index("## Verify a compiled relation offline")]
    heading, body = guide.read_text().split("\n\n", 1)
    for style in VARIANTS:
        directory = output / style
        directory.mkdir(parents=True, exist_ok=True)
        prefix = heading + "\n\n"
        if style in ("runner", "both"):
            prefix += instructions
            (directory / "preview.sh").write_bytes(runner)
        if style in ("notes", "both"):
            prefix += notes
        (directory / "SDK.md").write_text(prefix + body)
