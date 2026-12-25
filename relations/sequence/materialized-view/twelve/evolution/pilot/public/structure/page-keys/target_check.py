"""Smoke-test the key handoff on completed reviewed tasks without dispatching an author."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from cohesive_evals.evidence import dump, read_json, sha
from page_keys import pass_keys
from controls import variant


def solution(matrix, stage):
    """Use the same separate reader and preserve the reference projections in both outputs."""
    key = f"conventional{stage}"
    path = matrix / key / "references/Conventional.cs"
    case = read_json(matrix / "report.json")["conditions"]["cases"][key]
    if sha(path) != case["source"]:
        raise ValueError("Changed reference")
    code = pass_keys(variant(path.read_text(), "lookups", stage))
    if stage == 14:
        # RouteSearch has its own root page and must supply its own matched customer IDs.
        code = code.replace("Reference, string? Customer)>();", "Reference, string? Customer, string? CustomerId)>();")
        code = code.replace("l.reference,c.name from loads", "l.reference,c.name,c.id from loads")
        code = code.replace("routes.Add((rows.GetString(0), rows.GetString(1), rows[2] as string));",
                            "routes.Add((rows.GetString(0), rows.GetString(1), rows[2] as string, rows[3] as string));")
        code = code.replace("ReadVisits(routes.Select(r => r.Id).ToArray());",
                            "ReadVisits(routes.Select(r => r.Id).ToArray(), routes.ToDictionary(r => r.Id, r => r.CustomerId));")
    return code


def exercise(root, matrix, base, stage):
    """Check the complete target suite and restart under the same hidden observer."""
    from evaluate import evaluate

    name = f"Conventional{stage}"
    folder = base / name
    folder.mkdir(parents=True)
    path = folder / "submission.cs"
    path.write_text(solution(matrix, stage))
    dump(folder / "receipt.json", dict(name=name, source=sha(path)))
    entry = dict(name=name, arm="Conventional", stage=stage)
    output = base / "checks" / name
    evaluate(root, matrix, base, entry, output)
    record = read_json(output / "grade.json")
    case = read_json(matrix / "report.json")["conditions"]["cases"][name.lower()]
    if record["kind"] != "passed" or not record["reopened"] or record["verdicts"]["passed"] != case["passed"]:
        raise ValueError(f"Failed target {stage}")
    return name, dict(source=sha(path), scorer=record["scorer"], passed=len(case["passed"]), reopened=True)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("locked", type=Path)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as pool:
        checks = [pool.submit(exercise, args.locked.resolve(), args.matrix.resolve(),
                              args.output.resolve(), stage) for stage in (12, 14)]
        dump(args.output / "target.json", dict(check.result() for check in checks))
