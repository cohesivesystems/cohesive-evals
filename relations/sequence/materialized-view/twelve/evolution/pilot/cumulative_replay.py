"""Replay the cumulative follow-up with two additional SQL forms and route storage aliases."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cohesive_evals.evidence import read_json, sha, dump
from diagnostic import observe_reverse_arrays
from evaluate import evaluate
from freeze import files
from report import result


def observe(work):
    """Adapt the temporary observation view and command classification, keeping SQL and answers intact."""
    observe_reverse_arrays(work)
    path = work / "Probe.cs"
    text = path.read_text()
    marker = '            if (text.StartsWith("select "))\n                Queries.Add'
    if text.count(marker) != 1:
        raise ValueError("Unknown query observer")
    extra = """
            // Zero-based pair index with one-based PostgreSQL array subscripts.
            if (values is [string[] pairsFlat, string, int pageBound] && pairsFlat.Length % 2 == 0 &&
                text.Contains("from stops s join loads l on l.id=s.load_id join customers c on c.id=l.customer_id ") &&
                text.Contains("generate_series(0, cardinality($1::text[])/2-1) i ") &&
                text.Contains("where ($1::text[])[i*2+1]=l.customer_id and ($1::text[])[i*2+2]=s.facility_id)") &&
                text.EndsWith("and s.load_id>$2 order by s.load_id limit $3"))
            {
                ReverseLimits.Add(pageBound);
                return;
            }
"""
    path.write_text(text.replace(marker, extra + marker))
    program = work / "Program.cs"
    code = program.read_text()
    # Both join orders must still pass the same bound, exact pair and document checks.
    predicate = 'q.Sql.Contains("from facility_aliases ")'
    view = "create view observed as select g.name,"
    if code.count(predicate) != 1 or code.count(view) != 1:
        raise ValueError("Unknown alias assertion or publication view")
    code = code.replace(predicate, predicate + ' || q.Sql.Contains("join facility_aliases ")')
    # Public constructors still receive "routes". Only the persisted name is translated.
    program.write_text(code.replace(view, """create view observed as select
        case when g.name in ('route_routes','route:routes') then 'routes' else g.name end as name,"""))


def replay(base, matrix, output):
    """Regrade completed turns only. Require matching sources, feeds and original scoring inputs."""
    root = base / "locked"
    manifest = read_json(root / "manifest.json")
    if sha(root / "manifest.json") != (base / "sealed").read_text():
        raise ValueError("Changed freeze")
    for arm, digest in manifest["feeds"].items():
        if files(root / arm / "feed") != digest:
            raise ValueError(arm)
    for packet, digest in manifest["packets"].items():
        if files(root / packet) != digest:
            raise ValueError(packet)

    def run(entry):
        """Separate diagnostic grades from the original and record the effective program digest."""
        name = entry["name"]
        baseline = base / "grades" / name / "grade.json"
        target = output / name
        if not baseline.is_file() or target.exists():
            return
        original = read_json(baseline)
        if original["diagnosticProbe"] != manifest["probe"]:
            raise ValueError(f"Wrong original probe for {name}")
        digests = {}

        def observer(work):
            """Capture both changed scorer files before the isolated build."""
            observe(work)
            for filename in ("Program.cs", "Probe.cs"):
                digests[filename] = sha(work / filename)

        evaluate(root, matrix, base / "live", entry, target, observer=observer)
        grade = read_json(target / "grade.json")
        for key in ("source", "scorer", "name", "images", "calibration"):
            if grade[key] != original[key]:
                raise ValueError(f"Changed {key} for {name}")
        dump(target / "comparison.json", dict(**result(grade, entry["stage"], name), files=digests))

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(run, manifest["schedule"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    replay(args.base.resolve(), args.matrix.resolve(), args.output.resolve())
