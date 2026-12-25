"""Replay paired index runs from raw samples and require diagnostic and cost evidence."""
import argparse
import gzip
import json
from pathlib import Path
from statistics import median

from client import CELLS, COUNT, WARM
from cohesive_evals.evidence import dump, read_json, sha
from index_scale import CLIENT, HERE, IMAGE, MODES, SDK, SIZES, TASK, schedule
from report import summarize

PASSES = ("run", "reverse")


def collect(root):
    """Read only complete paired launches, preserving the actual sequence of the runner."""
    manifest = read_json(root / "run/manifest.json")
    trials = []
    for label in PASSES:
        folder = root / label
        if read_json(folder / "manifest.json") != manifest:
            raise ValueError("Different input manifests")
        for repeat, copies, mode in schedule(label == "reverse"):
            trials.append(read_json(folder / f"{repeat}-{copies}-{mode}.json"))
    return dict(manifest=manifest, trials=trials)


def validate(row, copies, mode, reverse):
    """Check the physical evidence separately from the measured HTTP latency distribution."""
    if (row["copies"], row["mode"]) != (copies, mode):
        raise ValueError("Unmatched trial")
    if tuple((c["operation"], c["clients"]) for c in row["cells"]) != CELLS:
        raise ValueError("Client drift")
    if row["writeMs"] <= 0 or row["walBytes"] <= 0:
        raise ValueError("Missing bulk insert cost")
    scans = row["scans"]
    if len(scans) != 2 or any(s["table"] != "entities" or s["loops"] != 1 or s["rows"] != 1 for s in scans):
        raise ValueError("Unexpected balance scan")
    [reservation] = [s for s in scans if s.get("index") != "entities_pkey"]
    if mode == "scan":
        if row["indexes"] or row["indexBytes"] or reservation["access"] != "Seq Scan":
            raise ValueError("Unexpected index in control")
        if reservation["filtered"] != 3 * (copies + 1) - 1:
            raise ValueError("Incorrect background size")
    else:
        [index] = row["indexes"]
        if (index["root"], index["field"], index["valid"]) != ("example/reservation", "orderId", True):
            raise ValueError("Wrong installed index")
        if row["indexBytes"] <= 0 or reservation["filtered"]:
            raise ValueError("Missing storage or selectivity evidence")
        # The first pass recorded relation-level scans. The reverse pass
        # also records the bitmap child name from the diagnostic plan.
        if reservation["access"] == "Bitmap Heap Scan":
            if reverse and reservation.get("bitmapIndexes") != [index["name"]]:
                raise ValueError("Wrong bitmap index")
        elif reservation.get("index") != index["name"]:
            raise ValueError("Missing indexed access")


def report(data):
    """Use the matched runner's pooled percentiles and per-launch throughput medians."""
    prior = read_json(TASK / "lean-rust/evidence/report.json")["conditions"]
    inputs = data["manifest"]
    if (inputs["postgres"], inputs["host"], inputs["client"], inputs["clientSha"], inputs["builder"],
            inputs["archive"], inputs["sources"]["Candidate.cohesive"]) != (
            IMAGE, SDK, CLIENT, sha(HERE / "client.py"), sha(HERE / "build-index.sh"),
            prior["checkpoint"]["databaseSha256"], prior["build"]["models"]["Candidate"]):
        raise ValueError("Unmatched build or archive")
    sequence = [(copies, mode, reverse) for reverse in (False, True)
                for _, copies, mode in schedule(reverse)]
    results = {}
    for row, (copies, mode, reverse) in zip(data["trials"], sequence, strict=True):
        validate(row, copies, mode, reverse)
        results.setdefault(str(copies + 1), {}).setdefault(mode, []).append(row)
    for copies in SIZES:
        for mode in MODES:
            trial = results[str(copies + 1)][mode]
            cells = zip(*(r["cells"] for r in trial), strict=True)
            results[str(copies + 1)][mode] = {
                "launches": len(trial),
                "medians": {k: round(median(r[k] for r in trial), 3)
                            for k in ("indexBytes", "writeMs", "walBytes")},
                "http": {f"{op}-{n}": summarize(group) for (op, n), group in zip(CELLS, cells, strict=True)},
            }
    return dict(warmup=WARM, samples=COUNT, inputs=inputs, results=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    data = collect(args.root)
    summary = report(data)
    args.output.mkdir(parents=True)
    raw = args.output / "trials.json.gz"
    raw.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    dump(args.output / "report.json", dict(rawSha256=sha(raw), **summary))
