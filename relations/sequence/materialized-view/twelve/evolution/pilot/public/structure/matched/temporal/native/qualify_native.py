"""Run stage 19 on a private feed with native history support and the frozen conventional reference."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from cohesive_evals.evidence import dump, read_json, sha
import editions
import mutations
import qualify17
import repair_study
import temporal
from time_faults import FAULTS
from visibility import replace

HERE = Path(__file__).resolve().parent


def reference(source, arm):
    """Keep the conventional reference unchanged and substitute the reviewed native relation."""
    if arm == "Cohesive":
        return (HERE / "Cohesive.cs").read_text()
    return temporal.adapt(source, arm)



# The native reference has no application-owned interval SQL to mutate.
# Exercise the same end-boundary fault in the conventional reference.
APPLY = "public Task<RouteDocument?> GetAsync(string id) => view.GetAsync(id);\n    public Task ApplyAsync<T>(T? before, T? after) where T : class => "
MUTANTS = [
    FAULTS[0],
    (FAULTS[1][0], "Conventional", *FAULTS[1][2:]),
    FAULTS[2],
    ("ignore-delete", "Cohesive", "EV-19-4", APPLY,
     APPLY + "before is DispatchName && after is null ? Task.CompletedTask : "),
    ("edition-first", "Cohesive", "EV-19-1", "names.Row.Name ?? editions.Row.Name",
     "editions.Row.Name ?? names.Row.Name"),
]


def faults(args):
    """Require each mutation to reach its assigned assertion on the same driver."""
    (args.output / "faults").mkdir()
    with patch.object(mutations, "evaluate", qualify17.evaluate):
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(lambda fault: mutations.check(args, fault), MUTANTS))


def evidence(args):
    """Reconcile the new run against the frozen driver, fixtures and unchanged controls."""
    manifest = read_json(temporal.HERE / "manifest.json")
    grades = args.output / "controls/grades"
    records = [r for r in manifest["records"] if r["repeat"] == 1]
    controls = {}
    references = {}
    for row in records:
        name, arm = row["name"], row["arm"]
        ref = read_json(grades / ("reference-" + arm) / "grade.json")
        neg = read_json(grades / name / "grade.json")
        expected = sha(HERE / "Cohesive.cs") if arm == "Cohesive" else row["reference"]
        if ref["source"] != expected or neg["source"] != row["starter"]:
            raise ValueError(f"Unexpected source for {name}")
        for grade in (ref, neg):
            if grade["scorer"] != row["scorer"] or grade["images"] != row["images"]:
                raise ValueError(f"Fixture drift for {name}")
        positive = repair_study.verdict(ref)
        negative = repair_study.verdict(neg)
        if positive != row["positive"] or negative != row["control"]:
            raise ValueError(f"Unexpected qualification result for {name}")
        references[arm] = dict(source=expected, **positive)
        controls[name] = dict(source=neg["source"], **negative)

    results = []
    for name, arm, expected, before, after in MUTANTS:
        original = (args.output / "controls" / f"reference-{arm}.cs").read_text()
        mutated = replace(original, before, after)
        if sha256(mutated.encode()).hexdigest() != sha(args.output / "faults" / (name + ".cs")):
            raise ValueError(f"Mutation drift for {name}")
        grade = read_json(args.output / "faults/grades" / name / "grade.json")
        if (grade["source"] != sha(args.output / "faults" / (name + ".cs"))
                or grade["scorer"] != records[0]["scorer"] or grade["images"] != records[0]["images"]
                or grade["kind"] != "behavior" or grade["verdicts"]["failed"] != expected):
            raise ValueError(name)
        results.append(dict(name=name, arm=arm, source=grade["source"], **repair_study.verdict(grade)))

    changes = {}
    for arm, original in manifest["feeds"].items():
        feed = args.locked / arm / "feed"
        current = {str(p.relative_to(feed)): sha(p) for p in sorted(feed.rglob("*")) if p.is_file()}
        if current.keys() != original.keys():
            raise ValueError(f"Feed layout changed for {arm}")
        for path, digest in current.items():
            if digest != original[path]:
                if arm != "Cohesive" or path not in {
                    f"lib/{lib}.{ext}" for lib in ("Cohesive.Relations", "Cohesive.Adapters.Postgres")
                    for ext in ("dll", "xml")
                }:
                    raise ValueError(f"Unexpected dependency change {path}")
                changes[path] = digest
    if not {"lib/Cohesive.Relations.dll", "lib/Cohesive.Adapters.Postgres.dll"} <= changes.keys():
        raise ValueError("Both native SDK assemblies must replace the baseline binaries")
    return dict(sdk="80ee8a5ab4aa62437b3a6f1ebec101963ce38f20", baseline=sha(temporal.HERE / "manifest.json"),
                replacements=changes, scorer=records[0]["scorer"], images=records[0]["images"],
                references=references, controls=controls, faults=results)


def run(args):
    """Run isolated fixtures or recheck local receipts without repeating execution."""
    with temporal.checks(), patch.object(editions, "adapt", reference):
        if args.action == "all":
            editions.qualify(args, True)
            editions.qualify(args, False)
            faults(args)
        dump(args.output / "qualification.json", evidence(args))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("all", "verify"))
    for key in ("matched", "locked", "matrix", "output"):
        parser.add_argument(key, type=Path)
    run(parser.parse_args())
