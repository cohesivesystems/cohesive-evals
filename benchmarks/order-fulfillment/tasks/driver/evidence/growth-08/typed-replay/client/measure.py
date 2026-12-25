"""Compare post-reader page construction in disposable copies of the two #164 implementations."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent
APP = Path("src/Fulfillment.Application")
sys.path.insert(0, str(HERE.parents[4] / "ranked"))
from page_oracle import Order, page


def cohort(size, width, mixed):
    """Return public warehouse facts, every eligible ticket and the independent top 50 at A."""
    ids = [f"P{i:03}" for i in range(size - 2)] + ["\ue000", "\U00010000"]
    assignments = {}
    lines = {}
    orders = {key: Order("Packed", width) for key in ids}
    stock = {("A", "x"): 2, ("B", "x"): 2, ("A", "short"): 1, ("B", "short"): width}
    for i, key in enumerate(ids):
        if mixed:
            site = "B" if i % 10 == 0 else "A"
            priority = (37 * i) % 101
            sku = {1: "short", 2: "missing"}.get(i % 4, "x")
        else:
            site = "B" if i < 16 else "A"
            priority = 10 if 16 <= i < 65 else 0
            if i >= 118:
                priority = 5
            sku = "x"
        assignments[key] = (site, priority)
        lines[key] = [(sku, 1), (sku, 1)]
        for j in range(2, width):
            lines[key].append((f"sku{j}", 1))
            stock[site, f"sku{j}"] = 1

    # Orders consume no shared stock, so disjoint pages of <=50 expose every eligible ID.
    eligible = []
    for start in range(0, size, 50):
        subset = {key: assignments[key] for key in ids[start:start + 50]}
        eligible.extend(page("A", orders, subset, lines, stock))
    eligible.sort(key=lambda row: row["orderId"].encode("utf-16-be"))
    return dict(name=f"{size}x{width}-{'mixed' if mixed else 'initial'}", remaining=width,
                assignments=[dict(orderId=k, location=s, priority=p) for k, (s, p) in assignments.items()],
                lines=[dict(id=f"{k}-{j}", orderId=k, sku=sku, quantity=q)
                       for k, ticket in lines.items() for j, (sku, q) in enumerate(ticket)],
                stock=[dict(location=s, sku=k, units=v) for (s, k), v in stock.items()],
                expected=page("A", orders, assignments, lines, stock), allEligible=eligible)


def digest(path):
    """Hash exact input bytes for repeatable code and fixture provenance."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(replay, work):
    """Build the probe from a reconstructed replay. Reject mismatched inputs before timing."""
    pins = json.loads((REPLAY / "manifest.json").read_text())
    patch = REPLAY.parent / "ranked/cohesive-mcp/submission.patch"
    if digest(patch) != pins["frozen"]["cohesive-mcp"]["submissionSha256"]:
        raise ValueError("Frozen submission digest mismatch")
    if digest(replay / APP / "packages.lock.json") != pins["locks"][str(APP / "packages.lock.json")]:
        raise ValueError("Replay dependency lock mismatch")
    # The application lock pins packages only. Also pin the actual declaration under test.
    if digest(replay / APP / "FulfillmentQueries.cs") != (
        "1d2cd3c6767d8844f4f8b56a1c0971ad412f4013029fddd6c75ecbbb491ea339"
    ):
        raise ValueError("Replay query digest mismatch")
    for name in ("packages", "src"):
        shutil.copytree(replay / name, work / name, ignore=shutil.ignore_patterns("bin", "obj"))
    for name in ("Directory.Build.props", "global.json", "NuGet.config"):
        shutil.copyfile(replay / name, work / name)
    app = work / APP
    # The frozen file also defines the same PickListEntry record used by the replay.
    (app / "PickList.cs").unlink()
    subprocess.run(["git", "apply", "--include=src/Fulfillment.Application/PickList.cs", str(patch)],
                   cwd=work, check=True)
    shutil.copyfile(HERE / "Program.cs", app / "Program.cs")
    fixtures = work / "cases.json"
    fixtures.write_text(json.dumps([cohort(120, 2, False), cohort(120, 2, True), cohort(120, 8, True),
                                    cohort(1200, 2, True), cohort(1200, 8, True)]))
    subprocess.run(["dotnet", "build", str(APP), "-c", "Release", "-p:RestoreLockedMode=true",
                    "-p:UseSharedCompilation=false", "-m:1"], cwd=work, check=True, timeout=180)
    dll = app / "bin/Release/net10.0/Fulfillment.Application.dll"
    result = subprocess.run(["dotnet", str(dll), str(fixtures)], cwd=work, text=True,
                            env={**os.environ, "DOTNET_TieredCompilation": "0"},
                            stdout=subprocess.PIPE, check=True, timeout=300)
    report = json.loads(result.stdout)
    report["tieredCompilation"] = False
    report["sha256"] = {p.name: digest(p) for p in
                        (fixtures, app / "PickList.cs", app / "FulfillmentQueries.cs",
                         HERE / "Program.cs", Path(__file__))}
    for case in report["cases"]:
        for arm in ("frozen", "typed"):
            case[arm + "Median"] = {
                unit: round(statistics.median(s[unit] for s in case[arm]), 4)
                for unit in ("microseconds", "bytes")
            }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("replay", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        report = run(args.replay.resolve(), Path(folder).resolve())
    args.output.write_text(json.dumps(report, indent=2) + "\n")
