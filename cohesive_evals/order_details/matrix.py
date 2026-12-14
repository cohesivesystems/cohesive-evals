"""Run matched SDK and hand-written Npgsql operations in an isolated Linux fixture."""

import gzip
import json
import re
from statistics import median

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.build import export_sdk
from cohesive_evals.order_details.load import build, percentile, read_trials
from cohesive_evals.order_details.placement import IMAGE, address, runner
from cohesive_evals.paired import TRIALS, compare
from cohesive_evals.postgres import IMAGE as POSTGRES
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture

CASES = (
    "basket",
    "siblings",
    "optional",
    "nested",
    "page",
    "insert",
    "update",
    "transaction",
    "optimistic",
)
READERS = ("csharp", "sdk")
COUNT = 128
ROUNDS = 12


class WrongResult(ValueError):
    """Distinguish failed result or rollback assertions from setup failures."""

    def __init__(self, assertion):
        """Keep the failed assertion for the shared PostgreSQL failure recorder."""
        self.assertion = assertion
        super().__init__(assertion)


def sources(folder):
    """Pin the probe separately from each candidate SDK export."""
    return {
        file.name: sha(file) for file in sorted(folder.glob("*.cs*")) if file.is_file()
    }


def collect(source, sdk, work):
    """Build committed sources and launch a fresh process and database per trial."""
    revision = capture("git", "rev-parse", "HEAD", cwd=sdk)
    export_sdk(sdk, revision, work / "sdk")
    client = build(source, work)
    result = work / "results"
    result.mkdir()
    manifest = {
        "sdk": revision,
        "sources": sources(source),
        "postgres": POSTGRES,
        "linux": IMAGE,
        "binaries": {
            file.name: sha(file) for file in sorted(client.parent.glob("*.dll"))
        },
    }
    for index, name in enumerate(TRIALS):
        print("Native operations", name, flush=True)
        with (
            runner("direct", []) as linux,
            verification_run(work / name, "order-matrix", WrongResult) as database,
        ):
            capture("docker", "network", "connect", linux.name, database.container)
            host = address(database.container, linux.name)
            folder = linux.install(client, "matrix")
            raw = capture(
                "docker",
                "exec",
                linux.name,
                "dotnet",
                f"{folder}/{client.name}",
                host,
                str(index),
                str(COUNT),
                str(ROUNDS),
                timeout=420,
            )
            data = json.loads(raw)
            if "failure" in data:
                raise WrongResult(data["failure"])
            data["postgresImage"] = database.image_id
            data["runtimes"] = capture(
                "docker", "exec", linux.name, "dotnet", "--list-runtimes"
            ).splitlines()
            data["client"] = sha(client)
            dump_path = result / f"{name}.json.gz"
            dump_path.write_bytes(
                gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
            )
    manifest["trials"] = {
        file.name: sha(file) for file in sorted(result.glob("*.json.gz"))
    }
    dump(result / "inputs.json", manifest)
    dump(result / "summary.json", summarize(result, source))
    return result


def batches(data, index):
    """Require every operation, alternating reader order and positive measured durations."""
    if (
        data["trial"] != index
        or data["count"] != COUNT
        or data["warmups"] != 6
        or data["rounds"] != ROUNDS
        or data["frequency"] != 1_000_000_000
        or data["version"] != "17.10"
        or data["checks"] != ["missing", "empty", "stale-rollback"]
    ):
        raise ValueError("Unexpected native operation settings")
    expected = (
        (name, r, reader)
        for r in range(ROUNDS)
        for name in (
            CASES[(index * 3 + r) % len(CASES) :]
            + CASES[: (index * 3 + r) % len(CASES)]
        )
        for reader in (READERS if (index + r) % 2 else READERS[::-1])
    )
    for key, row in zip(expected, data["observations"], strict=True):
        ticks = row["ticks"]
        if (
            (row["name"], row["round"], row["reader"]) != key
            or len(ticks) != COUNT
            or any(type(t) is not int or t <= 0 for t in ticks)
            or row["allocated"] <= 0
        ):
            raise ValueError(f"Invalid native operation {key}")
        yield (
            key,
            {
                "p50Us": median(ticks) / 1000,
                "p99Us": percentile(ticks) / 1000,
                "bytes": row["allocated"] / COUNT,
            },
        )


def summarize(folder, source):
    """Check the pinned inputs and report within-round ratios independently for each case."""
    manifest = read_json(folder / "inputs.json")
    if (
        manifest["sources"] != sources(source)
        or manifest["linux"] != IMAGE
        or manifest["postgres"] != POSTGRES
        or not re.fullmatch("[0-9a-f]{40}", manifest["sdk"])
        or manifest["trials"]
        != {f"{name}.json.gz": sha(folder / f"{name}.json.gz") for name in TRIALS}
    ):
        raise ValueError("Changed native operation inputs")
    groups = {name: {reader: [] for reader in READERS} for name in CASES}
    trials = read_trials(folder)
    first = trials[TRIALS[0]]
    for index, data in enumerate(trials.values()):
        if data["client"] != manifest["binaries"]["matrix.dll"] or any(
            data[k] != first[k] for k in ("postgresImage", "runtimes", "strategies")
        ):
            raise ValueError("Changed runtime or projection strategy")
        for (name, _, reader), values in batches(data, index):
            groups[name][reader].append(values)
    summary = {}
    for name, rows in groups.items():
        summary[name] = {}
        for metric in ("p50Us", "p99Us", "bytes"):
            control, candidate = ([row[metric] for row in rows[k]] for k in READERS)
            summary[name][metric] = {
                "csharp": median(control),
                "sdk": median(candidate),
                **compare(candidate, control),
                "trials": [
                    compare(candidate[i : i + ROUNDS], control[i : i + ROUNDS])[
                        "pairedRatio"
                    ]
                    for i in range(0, len(control), ROUNDS)
                ],
            }
    return {
        "runtime": {"postgres": first["postgresImage"], "dotnet": first["runtimes"]},
        "strategies": first["strategies"],
        "cases": summary,
    }


def replay(folder, source):
    """Fail offline if a stored report diverges from the raw trials."""
    result = summarize(folder, source)
    if result != read_json(folder / "summary.json"):
        raise ValueError("Stale native operation report")
    return result


def regression_checks(reference, current, *, http=False):
    """Flag persistent relative changes only when all trial ratios exceed a budget."""
    if http:
        measurements = {
            label: (reference["32"][label], current["32"][label])
            for label in ("pooledVsConventional", "leasedVsConventional")
        }
        budgets = {"requestsPerSecond": 0.90, "p50Us": 1.15, "p99Us": 1.25}
    else:
        if reference["runtime"] != current["runtime"]:
            raise ValueError("Changed PostgreSQL image or .NET runtime")
        measurements = {
            name: (reference["cases"][name], current["cases"][name]) for name in CASES
        }
        budgets = {"p50Us": 1.15, "p99Us": 1.25, "bytes": 1.10}
    alerts = []
    for name, (old, new) in measurements.items():
        for metric, factor in budgets.items():
            baseline = old[metric]["ratio" if http else "pairedRatio"]
            values = new[metric]["trials"]
            if len(values) != len(TRIALS) or min(*values, baseline) <= 0:
                raise ValueError("Incomplete regression comparison")
            limit = baseline * factor
            crossed = max(values) < limit if factor < 1 else min(values) > limit
            if crossed:
                alerts.append(
                    f"{name} {metric}: baseline {baseline:.3f}, limit {limit:.3f}, trials {values}"
                )
    if alerts:
        raise SystemExit(
            "Performance regression against C# ratios\n" + "\n".join(alerts)
        )
