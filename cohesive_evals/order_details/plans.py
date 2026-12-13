"""Replay captured Order Details SQL against independently seeded PGlite databases."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import LABELS
from cohesive_evals.order_details.fixture import (
    COUNTS,
    application,
    control,
    request,
)


def explain(pg, sql, key, conventional):
    """Use the endpoint's text, boolean and int4 parameter types for one custom plan."""
    args = {
        "sql": sql,
        "params": [key] if conventional else [key, "local", True, True, 2147483647],
        "paramTypes": [25] if conventional else [25, 25, 16, 16, 23],
    }
    if not conventional and sql.endswith("LIMIT 2147483647"):
        args["params"].pop()
        args["paramTypes"].pop()
    if not conventional and "$3" not in sql:
        args["params"] = args["params"][:2]
        args["paramTypes"] = args["paramTypes"][:2]
    command = "explain " + json.dumps(args)
    result = control(pg, command)
    if result["Plan"]["Actual Rows"] != COUNTS[key]:
        raise ValueError("Unexpected root cardinality")
    return result


def plans(root):
    """Check live traces against the timed services and save untimed plan diagnostics."""
    trial = read_json(root / "default1/results.json")
    seed = root / "default1/seed.json"
    if sha(seed) != trial["seedSha256"]:
        raise ValueError("Seed changed")
    results = {}
    with TemporaryDirectory(dir=root) as scratch:
        for label in LABELS:
            folder = root / "conditions" / label
            with application(folder, Path(scratch) / label, seed, "pglite", False) as (
                client,
                pg,
                version,
            ):
                control(pg, "trace")
                status, _ = request(client, "small")
                trace = control(pg, "stop")
                if (
                    status != 200
                    or trace != trial["trace"][label]
                    or version != trial["database"][label]
                ):
                    raise ValueError("Live execution differs from captured trial")
                (sql,) = trace["statements"]
                results[label] = {
                    key: explain(pg, sql, key, label == "conventional")
                    for key in ("small", "wide")
                }
    dump(root / "plans.json", results)
