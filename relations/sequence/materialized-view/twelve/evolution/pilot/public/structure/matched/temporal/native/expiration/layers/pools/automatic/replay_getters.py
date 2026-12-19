"""Replay all previously blocked stage 23 drafts and the reference without its annotation."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cohesive_evals.evidence import dump, read_json, sha
from pools import HERE as BASE, checks, qualify17, repair_study, replace
from study import seal

HERE = Path(__file__).resolve().parent


def sources():
    """Select the earlier startup failures by sealed outcome, never by the new run's results."""
    runs = read_json(BASE / "results/results.json")["runs"]
    blocked = {r["name"] for r in read_json(BASE / "guide.json") if "draft" in r["mappingErrors"]}
    for row in runs:
        if row["name"] not in blocked:
            continue
        path = BASE / "results" / (row["name"] + "-draft.cs")
        if row["draft"]["kind"] != "runtime" or row["draft"]["source"] != sha(path):
            raise ValueError(path)
        yield row["name"], path
    reference = replace((BASE / "Cohesive.cs").read_text(), "    [Cohesive.Model.ShapeIgnore]\n", "")
    if (HERE / "Cohesive.cs").read_text() != reference:
        raise ValueError("Unexpected reference edits")
    yield "reference-without-attribute", HERE / "Cohesive.cs"


def run(args):
    """Retain a separate diagnostic archive with the original scorer and database image IDs."""
    baseline = read_json(BASE / "manifest.json")["records"][0]
    root = args.output / "diagnostic"
    root.mkdir(parents=True)

    def grade(item):
        """Fail on provenance drift and report setup errors separately from behavioral misses."""
        name, source = item
        seal(source, root / name, name)
        qualify17.evaluate(args, root, dict(name=name, arm="Cohesive", stage=14))
        result = read_json(root / "grades" / name / "grade.json")
        if (result["source"] != sha(source) or result["scorer"] != baseline["scorer"]
                or result["images"] != baseline["images"]):
            raise ValueError(name)
        return dict(name=name, source=sha(source), **repair_study.verdict(result))

    with checks(), ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(grade, sources()))
    dump(HERE / "diagnostic.json", dict(sdk=(HERE / "sdk.txt").read_text().strip(),
                                        scorer=baseline["scorer"], images=baseline["images"], rows=rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("matched", "locked", "matrix", "binary", "previous", "output"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
