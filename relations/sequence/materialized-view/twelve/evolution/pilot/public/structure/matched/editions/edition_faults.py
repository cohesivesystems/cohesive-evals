"""Replay plausible partial implementations through the full issued-edition driver."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump
import mutations
from editions import checks, qualify17

ROUTE = """    readonly IMaterializedView<RouteDocument> view = LoadSearch.OpenRoute(sql, db, name, size, operators);

    public Task InitializeAsync() => view.InitializeAsync();
    public Task BackfillAsync() => view.BackfillAsync();
    public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);
    public Task ApplyAsync<T>(T? before, T? after) where T : class => view.ApplyAsync(before, after);"""

FAULTS = [
    ("live-first", "Cohesive", "EV-18-1", "issued.Row.Name ?? labels.Row.Name",
     "labels.Row.Name ?? issued.Row.Name"),
    ("hidden-stop", "Conventional", "EV-18-3", "where not s.route_hidden\n                    \"\"\";",
     "where true\n                    \"\"\";"),
    ("after-only", "Conventional", "EV-18-4", "images.OfType<LabelEdition>()",
     "new[] { (LabelEdition)change }"),
    ("no-reissue", "Cohesive", "EV-18-5", ROUTE,
     ROUTE.replace("=> view.ApplyAsync", "=> after is Load { ManifestEdition: not null } ? Task.CompletedTask : view.ApplyAsync")),
]


def run(args):
    """Use the existing isolated mutation runner with the extended grader."""
    (args.output/"faults").mkdir()
    with checks(), patch.object(mutations, "evaluate", qualify17.evaluate):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda fault: mutations.check(args, fault), FAULTS))
    dump(args.output/"faults.json", results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
