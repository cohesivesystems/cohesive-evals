"""Count physical code lines in frozen submissions, separating starter size and edit churn."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import read_json, sha
from cohesive_evals.runtime import capture


def measure(paths):
    """Run cloc once per batch, retaining duplicate solutions and checking physical totals."""
    paths = list(dict.fromkeys(paths))
    output = capture("cloc", "--json", "--quiet", "--by-file", "--skip-uniqueness", *paths)
    counts = json.loads(output)
    measured = {}
    for path in paths:
        item = counts[str(path)]
        physical = len(path.read_text().splitlines())
        if sum(item[key] for key in ("blank", "comment", "code")) != physical:
            raise ValueError(f"Unexpected line total for {path}")
        measured[path] = dict(**item, physical=physical, nonblank=physical - item["blank"])
    return counts["header"]["cloc_version"], measured


def annotate(directory, runs, starters):
    """Bind final and starting code counts to verified sources and add net LOC growth in place."""
    paths = [directory / row["filename"] for row in runs]
    version, counts = measure([*starters.values(), *paths])
    for path, row in zip(paths, runs, strict=True):
        initial = starters[row["arm"]]
        if sha(path) != row["source"] or sha(initial) != row["initial"]:
            raise ValueError(f"Unexpected starter or submission for {path}")
        row["loc"] = counts[path]
        row["netCode"] = counts[path]["code"] - counts[initial]["code"]
    return dict(cloc=version, starters={arm: counts[path] for arm, path in starters.items()})


def historical(directory):
    """Measure an existing six-arm archive without changing its frozen results or rebuilding SDKs."""
    from campaign import ARMS, prepare_net, starter

    source = directory / "results.json"
    runs = read_json(source)["runs"]
    fields = ("trial", "provider", "arm", "filename", "initial", "source", "added", "removed", "charged")
    records = [{key: row[key] for key in fields if key in row} for row in runs]
    with TemporaryDirectory() as tmp:
        starters = {}
        for arm in ARMS:
            if arm in ARMS[:3]:
                # Only the starter text is needed. The SDK binaries are never loaded.
                work, _, _ = prepare_net(Path(tmp) / arm, arm, Path(tmp))
                path = work / "Search.cs"
            else:
                path = Path(tmp) / (arm + ".ts")
                path.write_text(starter(arm))
            starters[arm] = path
        metadata = annotate(directory, records, starters)
    return dict(results=sha(source), **metadata, runs=records)
