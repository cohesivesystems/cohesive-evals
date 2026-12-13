"""Check the four HTTP trials and summarize equally weighted round medians."""

import argparse
from itertools import zip_longest
from pathlib import Path
from statistics import mean, median

from cohesive_evals.evidence import dump, read_json, sha

from runprobe import COUNTS, LABELS, STREAMING, TIMED


def schedule(arms):
    """Yield the expected sequence so that missing, extra or reordered batches fail."""
    for repeat in range(2 * len(arms)):
        start = repeat % len(arms)
        labels = arms[start:] + arms[:start]
        start = repeat % len(TIMED)
        for key in TIMED[start:] + TIMED[:start]:
            for label in labels[::-1] if repeat >= len(arms) else labels:
                yield repeat, key, label


def trial(path, prepared):
    """Verify settings, protocol evidence, raw sample digest and round medians."""
    meta = read_json(path / "results.json")
    raw = path / "samples.json"
    arms = STREAMING if "stream" in meta["binaries"] else LABELS
    if set(meta["binaries"]) != set(arms):
        raise ValueError(f"Unexpected services in {path}")
    if meta["autoPrepare"] != prepared or sha(raw) != meta["samplesSha256"]:
        raise ValueError(f"Setting or digest mismatch in {path}")
    if meta["engine"] == "pglite":
        if (path.parent / "sql-variants.json").exists():
            before, after = (meta["trace"][label] for label in ("cohesive", "direct"))
            if (
                arms != LABELS
                or before["binds"] != after["binds"]
                or len(before["binds"]) != 1
                or any(
                    t["executes"] != 1 or len(t["statements"]) != 1
                    for t in (before, after)
                )
                or before["statements"] == after["statements"]
            ):
                raise ValueError(
                    f"Expected different SQL with identical binds in {path}"
                )
        elif any(
            meta["trace"][label] != meta["trace"]["cohesive"] for label in arms[1:]
        ):
            raise ValueError(f"SQL or parameters changed in {path}")
        for label in arms:
            if meta["warmedProtocol"][label] != {
                "executes": 1,
                "parses": int(not prepared),
            }:
                raise ValueError(f"Unexpected protocol in {path} for {label}")
    values = {key: {label: [] for label in arms} for key in TIMED}
    for expected, batch in zip_longest(schedule(arms), read_json(raw)):
        if not batch or expected != (batch["repeat"], batch["key"], batch["label"]):
            raise ValueError(f"Invalid schedule in {path} at {expected}")
        if len(batch["ns"]) != 60 or min(batch["ns"]) <= 0:
            raise ValueError(f"Invalid request samples in {path} at {expected}")
        values[batch["key"]][batch["label"]].append(median(batch["ns"]) / 1000)
    if values != meta["mediansUs"]:
        raise ValueError(f"Round medians differ in {path}")
    return meta


def verify_streaming(root, baseline):
    """Link the separate process allocation and boundary checks to the HTTP samples."""
    data = read_json(root / "allocations" / "checked.json")
    limits = read_json(root / "boundaries" / "checked.json")
    if (
        data["seedSha256"] != baseline["seedSha256"]
        or data["engine"] != baseline["engine"]
        or limits["engine"] != baseline["engine"]
        or data["database"] != baseline["database"]["direct"]
        or limits["version"] != data["database"]
        or tuple(limits["labels"]) != STREAMING
        or data["callsPerBatch"] != 100
    ):
        raise ValueError("Database, fixtures or service configuration changed")
    for key in TIMED:
        for label in STREAMING:
            batches = data["batchBytes"][label][key]
            if (
                len(batches) != 5
                or min(batches) <= 0
                or median(batches) / 100 != data["medianBytesPerRead"][key][label]
            ):
                raise ValueError(f"Invalid allocation summary for {key}, {label}")
    for name in ("details", "availability"):
        responses = limits["observations"]
        accepted = responses[f"bytes-{name}-1000000"]
        rejected = responses[f"bytes-{name}-1000001"]
        if (
            accepted["status"] != 200
            or accepted["length"] != 1_000_000
            or rejected["status"] != 422
            or rejected["sha256"] != baseline["responses"]["over"]["sha256"]
        ):
            raise ValueError(f"Invalid byte limits for {name}")


def verify_variants(root, baseline):
    """Check the only intentional DLL differences and the nested command measurements."""
    variants = read_json(root / "variants.json")
    stages = read_json(root / "allocations/stages.json")
    expected = {"cohesive": "baseline", "stream": "cached", "direct": "positional"}
    if {k: v["version"] for k, v in variants.items()} != expected or set(stages) != set(
        expected
    ):
        raise ValueError("Unexpected command variants")
    hashes = set()
    for label, variant in variants.items():
        data = stages[label]
        digest = baseline["binaries"][label]["Cohesive.Adapters.Postgres.dll"]
        hashes.add(digest)
        if digest != variant["adapterSha256"] or data["adapterSha256"] != digest:
            raise ValueError(f"Adapter mismatch for {label}")
        if (
            data["sameTextObject"] != (label != "cohesive")
            or data["callsPerBatch"] != 1000
        ):
            raise ValueError(f"Unexpected SQL reuse for {label}")
        if baseline["engine"] == "pglite":
            sql = baseline["trace"][label]["statements"][0]
            if data["sqlCharacters"] != len(sql.encode("utf-16-le")) // 2:
                raise ValueError(f"Unexpected command length for {label}")
        for stage in ("input", "bind", "command"):
            counts = data["batchBytes"][stage]
            if len(counts) != 5 or min(counts) <= 0:
                raise ValueError(f"Missing {stage} batches for {label}")
    if len(hashes) != len(expected):
        raise ValueError("Expected three distinct adapter binaries")


def summarize(root):
    """Reject unmatched binaries or inputs and aggregate fresh runs within each setting."""
    commands = (root / "variants.json").exists()
    results = {}
    baseline = None
    for mode in ("default", "prepared"):
        records = [trial(root / f"{mode}{i}", mode == "prepared") for i in (1, 2)]
        for record in records:
            current = {
                k: record[k]
                for k in (
                    "binaries",
                    "seedSha256",
                    "responses",
                    "database",
                    "engine",
                    "dotnet",
                    "node",
                    "arch",
                    "system",
                    "trace",
                )
            }
            if baseline is None:
                baseline = current
            if baseline != current:
                raise ValueError(
                    "The database, binaries, input, response or SQL changed"
                )
        arms = STREAMING if "stream" in baseline["binaries"] else LABELS
        results[mode] = {}
        for key in TIMED:
            times = {
                label: [t for r in records for t in r["mediansUs"][key][label]]
                for label in arms
            }
            avg = {label: mean(t) for label, t in times.items()}
            wins = {
                label: sum(
                    a < b for a, b in zip(times["direct"], times[label], strict=True)
                )
                for label in reversed(arms[:-1])
            }
            results[mode][key] = {
                "meanUs": avg,
                "directWins": wins,
                "directReductionPercent": 100 * (1 - avg["direct"] / avg["cohesive"]),
                "cohesiveOverConventional": avg["cohesive"] / avg["conventional"],
            }
            if arms == STREAMING:
                results[mode][key].update(
                    {
                        "streamReductionPercent": 100
                        * (1 - avg["stream"] / avg["cohesive"]),
                        "fusionReductionPercent": 100
                        * (1 - avg["direct"] / avg["stream"]),
                        "streamWinsOverBuffered": sum(
                            a < b
                            for a, b in zip(
                                times["stream"], times["cohesive"], strict=True
                            )
                        ),
                    }
                )
                if commands:
                    cell = results[mode][key]
                    cell["cacheReductionPercent"] = cell.pop("streamReductionPercent")
                    cell["bindingReductionPercent"] = cell.pop("fusionReductionPercent")
                    cell["cacheWinsOverBaseline"] = cell.pop("streamWinsOverBuffered")
    if commands:
        verify_variants(root, baseline)
    sql = (root / "sql-variants.json").exists()
    if sql:
        variants = read_json(root / "sql-variants.json")
        for label, version in (("direct", "folded"), ("cohesive", "baseline")):
            if variants[label] != {
                "version": version,
                "adapterSha256": baseline["binaries"][label][
                    "Cohesive.Adapters.Postgres.dll"
                ],
            }:
                raise ValueError("Unexpected SQL adapter")
        if len({v["adapterSha256"] for v in variants.values()}) != 2:
            raise ValueError("Expected two distinct adapters")
    if (root / "sdk.json").exists():
        binaries = baseline["binaries"]
        compiled = binaries["direct"]
        allowed = (
            "Cohesive.Adapters.Postgres.dll"
            if commands or sql
            else "Fulfillment.Application.dll"
        )
        if any(
            binaries[label].keys() != compiled.keys()
            or any(
                binaries[label][name] != compiled[name]
                for name in compiled
                if name != allowed
            )
            for label in arms[1:-1]
        ):
            raise ValueError(
                "Generic and compiled services used different dependencies"
            )
        guard = read_json(root / "guard" / "checked.json")
        if (
            guard["adapterSha256"] != compiled["Cohesive.Adapters.Postgres.dll"]
            or guard["database"] != baseline["database"]["direct"]
            or guard["engine"] != baseline["engine"]
            or set(guard["noFallback"]) != {"missing", *COUNTS}
        ):
            raise ValueError(
                "Compiled-only verification does not match the timed application"
            )
    if arms == STREAMING:
        verify_streaming(root, baseline)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    dump(args.root / "summary.json", summarize(args.root))
