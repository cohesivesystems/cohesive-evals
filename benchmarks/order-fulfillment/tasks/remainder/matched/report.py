"""Audit balanced timing runs and retain exact samples independently of the measured processes."""
import argparse
import gzip
import json
from math import ceil
from pathlib import Path
from statistics import median

from client import CELLS, COUNT, WARM
from cohesive_evals.evidence import dump, read_json, sha
from measure import ARMS, CLIENT, HERE, IMAGE, LOCK, REFERENCE, SDK, TASK


def summarize(groups):
    """Report nearest-rank tail latency across requests and median throughput across runs."""
    ns = []
    rates = []
    for row in groups:
        elapsed, samples = row["elapsedNs"], row["samplesNs"]
        if len(samples) != COUNT or any(type(x) is not int or x <= 0 for x in samples):
            raise ValueError("Invalid or missing samples")
        if type(elapsed) is not int or elapsed < max(samples) or sum(samples) > row["clients"] * elapsed:
            raise ValueError("Impossible elapsed time")
        ns.extend(samples)
        rates.append(COUNT * 1e9 / elapsed)
    ns.sort()
    return dict(n=len(ns), ms={f"p{q}": round(ns[ceil(len(ns) * q / 100) - 1] / 1e6, 3)
                               for q in (50, 95, 99)}, rps=round(median(rates), 1),
                trialRps=[round(rate, 1) for rate in rates])


def report(data):
    """Reject incomplete matrices, changed client bytes and mismatched prior or model pins."""
    manifest = data["manifest"]
    if (manifest["postgres"], manifest["sdk"], manifest["client"], manifest["clientSha"]) != (
            IMAGE, SDK, CLIENT, sha(HERE / "client.py")):
        raise ValueError("Fixture drift")
    prior = read_json(TASK / "lean-rust/evidence/report.json")["conditions"]
    result = {}
    for arm in ARMS:
        pin = manifest["arms"][arm]
        if arm == "lean-rust":
            archive = prior["checkpoint"]["databaseSha256"]
            if pin["sources"]["Candidate.cohesive"] != prior["build"]["models"]["Candidate"]:
                raise ValueError("Changed deployment")
        else:
            archive = REFERENCE["arms"][arm]["databaseSha256"]
            if pin["sources"][LOCK] != REFERENCE["arms"][arm]["packageLockSha256"]:
                raise ValueError("Dependency drift")
        if pin["archive"] != archive:
            raise ValueError("Checkpoint drift")
        trials = [data[f"{i}-{arm}"] for i in range(len(ARMS))]
        for trial in trials:
            if tuple((row["operation"], row["clients"]) for row in trial) != CELLS:
                raise ValueError("Cell drift")
        result[arm] = {f"{op}-{n}": summarize(groups)
                       for (op, n), groups in zip(CELLS, zip(*trials), strict=True)}
    return dict(warmupPerCell=WARM, iterations=COUNT, results=result)


def retain(folder, output):
    """Archive the individual latencies and separate diagnostic runs after complete validation."""
    data = {p.stem: read_json(p) for p in sorted(folder.glob("*.json"))}
    summary = report(data)
    traces = {arm: data.pop(arm + "-plans") for arm in ARMS}
    output.mkdir(parents=True)
    raw = output / "timings.json.gz"
    raw.write_bytes(gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0))
    dump(output / "plans.json", traces)
    dump(output / "report.json", dict(rawSha256=sha(raw), **summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    retain(args.run, args.evidence)
