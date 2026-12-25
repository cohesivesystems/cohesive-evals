"""Measure ordering, duplicate checks and JSON emission independently of database work."""

import argparse
import json
import shutil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from cohesive_evals.evidence import dump, read_json, sha
from cohesive_evals.order_details.experiments import ADAPTER
from cohesive_evals.order_details.fixture import COUNTS, fixture
from cohesive_evals.order_details.prepared import cases, comparison, report
from cohesive_evals.runtime import capture, run


def readers(out):
    """Run the two published adapter builds in opposite orders across two pairs."""
    _, previous, candidate = comparison(out).labels
    return previous, candidate, candidate, previous


def children(keys):
    """Enrich shuffled fixture rows with independent stock values before timing."""
    seed, _ = fixture(COUNTS)
    stock = {item["sku"]: item["available"] for item in seed["inventory"]}
    return {
        key: [
            dict(row, availableStock=stock[row["sku"]])
            for row in seed["reservations"]
            if row["orderId"] == key
        ]
        for key in keys
    }


def collect(root, out):
    """Build against the timed service DLLs and alternate them in separate processes."""
    order = readers(out)
    folders = {
        label: root
        / "conditions"
        / label
        / "src/Fulfillment.Application/bin/Release/net10.0"
        for label in set(order)
    }
    hosts = read_json(out / "first/prepared.json")["hosts"]
    for label, folder in folders.items():
        if {p.name: sha(p) for p in folder.glob("*.dll")} != hosts[label]["binaries"]:
            raise ValueError("Service binaries have changed")
    with TemporaryDirectory(dir=root) as temp:
        dest = Path(temp) / "bin"
        dest.mkdir()
        inputs = dest / "inputs.json"
        dump(inputs, children(cases(out)))
        source = Path(__file__).resolve().parent / "Finish"
        project = Path(temp) / "Finish"
        shutil.copytree(source, project, ignore=shutil.ignore_patterns("bin", "obj"))
        run(
            "dotnet",
            "build",
            project,
            "-c",
            "Release",
            "-o",
            dest,
            f"-p:ServiceBin={folders[order[1]]}",
            "-p:NuGetAudit=false",
            cwd=root,
        )
        rows = []
        for label in order:
            shutil.copy2(folders[label] / ADAPTER, dest / ADAPTER)
            data = json.loads(
                capture(
                    "dotnet",
                    dest / "Cohesive.Relations.Benchmarks.dll",
                    inputs,
                    cwd=dest,
                )
            )
            rows.append({"label": label, **data})
        dump(out / "finish.json", rows)


def summary(out):
    """Verify the matched HTTP evidence and summarize medians of batch means per process."""
    if report(out) != read_json(out / "summary.json"):
        raise ValueError("HTTP comparison changed")
    rows = read_json(out / "finish.json")
    order = readers(out)
    if tuple(row["label"] for row in rows) != order:
        raise ValueError("Run order changed")
    manifest = read_json(out / "readers.json")
    output = {}
    for key in cases(out):
        by_label = {label: [] for label in order[:2]}
        allocations = {label: [] for label in order[:2]}
        for row in rows:
            label = row["label"]
            samples = row["meanUsByBatch"][key]
            if (
                manifest[label]["adapterSha256"] != row["adapterSha256"]
                or len(samples) != 12
                or min(samples) <= 0
            ):
                raise ValueError("Unexpected adapter or sample")
            by_label[label].append(median(samples))
            if "bytesByBatch" in row:
                allocated = row["bytesByBatch"][key]
                if len(allocated) != 12 or min(allocated) <= 0:
                    raise ValueError("Invalid JSON allocation batch")
                allocations[label].append(median(allocated))
        output[key] = {
            "processUs": by_label,
            "ratio": median(by_label[order[1]]) / median(by_label[order[0]]),
        }
        if any(allocations.values()):
            if any(len(values) != 2 for values in allocations.values()):
                raise ValueError("Missing allocation process")
            output[key]["processBytes"] = allocations
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not args.verify:
        collect(Path.cwd(), args.out.resolve())
    result = summary(args.out)
    path = args.out / "finish-summary.json"
    if args.verify:
        if result != read_json(path):
            raise ValueError("Stale projection measurement")
        print("Verified four projection runs and three prepared HTTP trials")
    else:
        dump(path, result)
