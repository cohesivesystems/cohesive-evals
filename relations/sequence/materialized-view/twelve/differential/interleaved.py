"""Measure and validate interleaved changes against independent document and LRU checks."""
import argparse
from collections import OrderedDict
import json
from pathlib import Path

from measure import build, capture, pilot, run, sha, verification_run


def validate(db, result, arm, count, window):
    """Reject incomplete schedules and classify cache or document mismatches separately."""
    if "failure" in result:
        raise pilot.VerdictError(db, result["failure"])
    rows = result["stats"]
    order = [row["Root"] for row in rows if row["Phase"] == 0]
    if sorted(order) != list(range(count)):
        raise ValueError(f"Incomplete first pass in {db}")
    expected = [(root, phase) for offset in range(0, count, window)
                for phase in (0, 1) for root in order[offset:offset + window]]
    expected.extend((root, 2) for root in order)
    capacity = int(arm) if arm.isdigit() else 0
    pages = OrderedDict()
    hits = 0
    for (root, phase), row in zip(expected, rows, strict=True):
        if (root, phase, (root + phase) % 3) != (row["Root"], row["Phase"], row["Kind"]):
            raise ValueError(f"Wrong schedule in {db}")
        if row["Us"] <= 0 or row["Bytes"] <= 0:
            raise ValueError(f"Invalid observation in {db}")
        if row["Hit"] != (root in pages):
            raise pilot.VerdictError(db, f"Unexpected cache decision on {root} pass {phase}")
        hits += row["Hit"]
        pages[root] = True
        pages.move_to_end(root)
        if len(pages) > capacity:
            pages.popitem(last=False)
    misses = len(rows) - hits if capacity else 0
    counters = dict(Roots=len(pages), Patched=hits, Reacquired=misses, Evicted=misses-len(pages))
    if result["cache"] != (None if arm == "conventional" else counters):
        raise pilot.VerdictError(db, f"Unexpected worker counters {result['cache']}")
    return order


def measure(output, sdk, smoke):
    """Run mirrored rounds on isolated databases and retain each verified process result."""
    count, window = (32, 8) if smoke else (2048, 128)
    arms = ["conventional", "refresh", str(window * 2), str(count)]
    with verification_run(output, "multi", pilot.VerdictError) as session:
        session.condition = "build"
        folder = output / "bench"
        inputs = build(folder, sdk, False, interleaved=True)
        runs = []
        schedule = None
        with pilot.mongo(session) as (mongo, image):
            for turn in range(1 if smoke else 2):
                for arm in (arms if turn == 0 else reversed(arms)):
                    db = session.condition = f"loads_{turn}_{arm}"
                    capture("docker", "exec", session.container, "createdb", "-U", "postgres", db)
                    result = run("dotnet", str(folder / "bin/Release/net10.0/Delta.dll"),
                                 session.port, mongo, db, arm, str(count), str(window),
                                 text=True, stdout=-1, timeout=600)
                    data = json.loads(result.stdout)
                    order = validate(db, data, arm, count, window)
                    if schedule is not None and order != schedule:
                        raise ValueError("Unmatched root order")
                    schedule = order
                    record = dict(turn=turn, arm=arm, **data)
                    runs.append(record)
                    (output / f"{db}.json").write_text(json.dumps(record))
                    print(db, data["cache"], flush=True)
        session.report(dict(sdk=capture("git", "-C", str(sdk), "rev-parse", "HEAD"),
                            count=count, window=window, mongoImage=image,
                            dotnet=capture("dotnet", "--version"), inputs=inputs,
                            driver=sha(Path(__file__)), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve(), args.smoke)

