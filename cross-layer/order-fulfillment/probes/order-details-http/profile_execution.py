"""Reproduce or verify paired Npgsql controls outside the timed HTTP services."""

import argparse
import gzip
import json
import shutil
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import COLUMN_LOOKUP, ROUNDS
from cohesive_evals.order_details.fixture import (
    AUTO_PREPARE_MIN_USAGES,
    COUNTS,
    database,
    fixture,
    indexed_layout,
)
from cohesive_evals.order_details.placement import local_env
from cohesive_evals.order_details.sampling import BATCH, schedule
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.runtime import capture, run

HERE = Path(__file__).resolve().parent / "npgsql"
PROVIDER = "e2bcafe1660fe4543fe9dfcabed972ec8d32259e5ea8009462ce1de23c7034c2"
VARIANTS = {
    "shape": ("generated", "constants", "short", "padded", "leased", "retained"),
    "lifetime": ("generated", "reused", "short", "padded", "open", "retained"),
}
INTERVALS = {
    "total": (0, 5),
    "build": (0, 1),
    "dispatch": (1, 2),
    "await": (2, 3),
    "read": (3, 4),
    "dispose": (4, 5),
    "execute": (1, 3),
}


def check_trial(data, kind):
    """Check treatment isolation, the prepared executions and every returned row count."""
    names = VARIANTS[kind]
    sql = data["variants"]
    generated = sql["generated"]
    if (
        tuple(sql) != names
        or sha256(generated.encode()).hexdigest() != COLUMN_LOOKUP.sql_sha256
    ):
        raise ValueError("Unrecognized prepared lookup")
    if (
        sha256(sql["short"].encode()).hexdigest()
        != "b1c6f619ad9e862b3a28300c15cff8db0c696ae70acb04bd216a4a69772ef82a"
    ):
        raise ValueError("Unrecognized short control")
    if sql["short"].ljust(len(generated)) != sql["padded"] or len(sql["short"]) >= len(
        generated
    ):
        raise ValueError("Invalid padding control")
    if kind == "shape" and sql["constants"] != generated.replace(
        "$3 AS", "true AS"
    ).replace("$4 AS", "true AS"):
        raise ValueError("Changed constant treatment")
    if any(
        sql[k] != generated for k in names if k not in ("constants", "short", "padded")
    ):
        raise ValueError("Connection treatment changed the query")
    before, after = ({r["key"]: r for r in data[k]} for k in ("before", "after"))
    if len({s["pid"] for s in data["before"] + data["after"]}) != 1:
        raise ValueError("Pool switched PostgreSQL backend")
    # Several lifecycle controls share one SQL string and one prepared counter.
    keys = {next(k for k in names if sql[k] == text) for text in sql.values()}
    if (
        before.keys() != keys
        or after.keys() != keys
        or any(len(data[k]) != len(keys) for k in ("before", "after"))
    ):
        raise ValueError("Missing statements")
    for key, start in before.items():
        end = after[key]
        calls = sum(text == sql[key] for text in sql.values()) * ROUNDS * BATCH
        if (
            start["generic"] <= 0
            or end["custom"] != start["custom"]
            or end["generic"] - start["generic"] != calls
        ):
            raise ValueError("Unexpected prepared execution count")
    batches = data["observations"]
    if data["clock"] <= 0 or [x["name"] for x in batches] != [
        name for name, _ in schedule(names, ("small",), ROUNDS)
    ]:
        raise ValueError("Unbalanced driver trial")
    for batch in batches:
        if len(batch["samples"]) != BATCH or any(
            len(row) != 7
            or row[6] != COUNTS["small"]
            or row[:6] != sorted(row[:6])
            or row[5] <= row[0]
            for row in batch["samples"]
        ):
            raise ValueError("Incomplete driver batch")


def report(root):
    """Summarize paired batch medians in microseconds, retaining within-trial variation."""
    result = {}
    for kind in VARIANTS:
        times = defaultdict(lambda: defaultdict(list))
        for trial in TRIALS:
            with gzip.open(root / kind / f"{trial}.json.gz", "rt") as file:
                data = json.load(file)
            check_trial(data, kind)
            for batch in data["observations"]:
                for phase, (start, end) in INTERVALS.items():
                    values = [
                        (r[end] - r[start]) * 1e6 / data["clock"]
                        for r in batch["samples"]
                    ]
                    times[batch["name"]][phase].append(median(values))
        contrasts = [(name, "generated") for name in VARIANTS[kind][1:]] + [
            ("short", "padded")
        ]
        if kind == "lifetime":
            contrasts.append(("retained", "open"))
        result[kind] = {}
        for candidate, control in contrasts:
            summary = {}
            for phase in INTERVALS:
                new, old = times[candidate][phase], times[control][phase]
                diffs = [x - y for x, y in zip(new, old, strict=True)]
                summary[phase] = {
                    **compare(new, old),
                    "deltaUs": median(diffs),
                    "trialDeltasUs": [
                        median(diffs[i : i + ROUNDS])
                        for i in range(0, len(diffs), ROUNDS)
                    ],
                }
            result[kind][f"{candidate}/{control}"] = summary
    return result


def collect(work, prepared):
    """Use a fresh --execution workspace for the verified provider and fixture seeder."""
    from prepare import BIN, BUILD

    if work.is_relative_to(HERE.parents[4]):
        raise ValueError("Choose a fresh output directory outside the checkout")
    service = prepared / "conditions/typed_binding"
    if sha(service / BIN / "Npgsql.dll") != PROVIDER:
        raise ValueError("Npgsql build changed")
    reference = read_json(prepared / "results/first/prepared.json")["hosts"][
        "typed_binding"
    ]
    work.mkdir()
    src = work / "Driver"
    shutil.copytree(HERE / "Driver", src, ignore=shutil.ignore_patterns("bin", "obj"))
    run(
        "dotnet",
        "build",
        src / "Execution.csproj",
        *BUILD,
        f"-p:ServiceBin={service / BIN}",
        cwd=src,
        timeout=300,
    )
    seed = work / "seed.json"
    dump(seed, fixture(COUNTS)[0])
    if sha(seed) != reference["seed"]:
        raise ValueError("Different fixture")
    query = work / "lookup.sql"
    query.write_text(reference["before"]["sql"])
    for kind in VARIANTS:
        folder = work / kind
        folder.mkdir()
        for trial in TRIALS:
            path = folder / trial
            path.mkdir()
            with database(path, "native", prepared) as (
                connection,
                _,
                image,
                container,
            ):
                if image != reference["version"]:
                    raise ValueError("Different PostgreSQL image")
                env = local_env(
                    ConnectionStrings__Orders=connection.dsn(),
                    FULFILLMENT_SETUP="1",
                    ORDER_DETAILS_READER="typed_binding",
                )
                run(
                    "dotnet",
                    service / BIN / "Fulfillment.Application.dll",
                    "--seed",
                    seed,
                    cwd=service,
                    env=env,
                    timeout=180,
                )
                capture(
                    "docker",
                    "exec",
                    container,
                    "psql",
                    "-U",
                    "postgres",
                    "-c",
                    "ANALYZE",
                )
                layout = json.loads(capture("node", prepared / "native.mjs", container))
                if layout != indexed_layout("typed_binding"):
                    raise ValueError("Unexpected native layout")
                raw = path / "driver.json"
                run(
                    "dotnet",
                    src / "bin/Release/net10.0/Execution.dll",
                    query,
                    raw,
                    kind,
                    cwd=src,
                    env=local_env(
                        NATIVE=connection.dsn()
                        + f";Max Auto Prepare=32;Auto Prepare Min Usages={AUTO_PREPARE_MIN_USAGES}",
                    ),
                    timeout=180,
                )
                check_trial(read_json(raw), kind)
                (folder / f"{trial}.json.gz").write_bytes(
                    gzip.compress(raw.read_bytes(), compresslevel=3, mtime=0)
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "--prepared",
        type=Path,
        help="Completed --execution work directory for a fresh run",
    )
    args = parser.parse_args()
    root = args.path.resolve()
    if args.prepared:
        collect(root, args.prepared.resolve())
        dump(root / "summary.json", report(root))
    elif report(root) != read_json(root / "summary.json"):
        raise ValueError("Stale driver summary")
    print("Verified both Npgsql comparisons")
