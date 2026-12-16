"""Isolate warm page projection using the SDK archives from a trusted grouped comparison."""
import argparse
import json
import os
from pathlib import Path
import shutil

from compare import HERE, compile_sdk
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.runtime import capture


def measure(output, build):
    """Reuse the qualified plan, alternate process order and fail on any mismatched reference."""
    baseline = read_json(HERE / "children-comparison.json")["conditions"]
    report = read_json(build / "report.json")
    if not report["passed"] or report["conditions"]["revisions"] != baseline["revisions"]:
        raise ValueError("Expected the successful grouped child comparison")
    output.mkdir(parents=True)
    template = output / "template"
    (template / "scorer").mkdir(parents=True)
    shutil.copy(HERE / "ChildPages.cs", template / "scorer/Program.cs")
    shutil.copy(HERE / "Contract.cs", template)
    shutil.copy(HERE.parent / "LoadSearch.csproj", template)
    (template / "references").mkdir()
    source = template / "references/Cohesive.cs"
    shutil.copy(HERE / "references/Cohesive.cs", source)
    substitute(source, ("static readonly RootedRelation<Document> Plan", "internal static readonly RootedRelation<Document> Plan"))
    arms = ("parent", "candidate")
    for arm in arms:
        adapter = build / (arm + "-sdk") / "src/adapters/Cohesive.Adapters.Postgres"
        compile_sdk(output / arm, template, adapter / "Cohesive.Adapters.Postgres.csproj")
    runs = []
    # Disable tier transitions so a short process does not time a changing mix of JIT tiers.
    for index in range(6):
        for arm in arms if index % 2 == 0 else reversed(arms):
            result = capture("dotnet", "bin/Release/net10.0/LoadSearch.dll", cwd=output / arm,
                             env=dict(os.environ, DOTNET_TieredCompilation="0"))
            runs.append(dict(round=index, arm=arm, samples=json.loads(result)))
            print(index, arm, flush=True)
    paths = ("child_pages.py", "ChildPages.cs", "Contract.cs", "references/Cohesive.cs", "../LoadSearch.csproj",
             "children-comparison.json", "compare.py", "typescript_compare.py")
    data = dict(revisions=baseline["revisions"], dotnet=capture("dotnet", "--version"),
                inputs={p: sha(HERE / p) for p in paths}, runs=runs)
    (output / "report.json").write_text(json.dumps(data, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.build.resolve())
