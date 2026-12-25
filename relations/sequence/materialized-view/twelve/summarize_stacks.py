"""Aggregate verified EventPipe and Xcode captures without publishing raw process traces."""
import argparse
from collections import Counter
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

from qualify import HERE
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.runtime import capture, run



def native(path):
    """Count only running dotnet samples, resolving Instruments' shared XML nodes."""
    xml = path.with_suffix(".xml")
    run("xcrun", "xctrace", "export", "--input", path, "--xpath",
        '/trace-toc/run[@number="1"]/data/table[@schema="time-profile"]', "--output", xml)
    tree = ET.parse(xml)
    ids = {node.get("id"): node for node in tree.iter() if node.get("id")}

    def resolve(node):
        """Follow references to previously defined processes, frames and stacks."""
        return ids[node.get("ref")] if node.get("ref") else node

    leaves = Counter()
    scheduling = Counter()
    threads = Counter()
    times = []
    for row in tree.iter("row"):
        if (resolve(row.find("thread-state")).text != "Running"
                or not resolve(row.find("process")).get("fmt").startswith("dotnet (")
                or resolve(row.find("weight")).text != "1000000"):
            raise ValueError("Unexpected process, sampling state or weight")
        times.append(int(resolve(row.find("sample-time")).text))
        frames = [resolve(node).get("name") for node in resolve(row.find("tagged-backtrace"))]
        leaf = frames[0]
        leaves["unresolved" if leaf.startswith("0x") else leaf] += 1
        thread = resolve(row.find("thread")).get("fmt").split(" (")[0]
        threads[thread] += 1
        if "ThreadNative_YieldThread" in frames:
            scheduling["yield"] += 1
        elif "ThreadNative_SpinWait" in frames:
            scheduling["spin"] += 1
    if not times or max(times) - min(times) < 4_000_000_000:
        raise ValueError("Missing native samples")
    return dict(samples=len(times), firstMs=min(times) / 1e6, lastMs=max(times) / 1e6,
                yieldCount=scheduling["yield"], spinCount=scheduling["spin"],
                threads=threads, topLeaves=dict(leaves.most_common(12)))


def analyze(managed, instruments, output):
    """Pair existing reports with raw traces and reject stale inputs or unrelated windows."""
    for folder, name in ((managed, "client-stacks.json"), (instruments, "native-stacks.json")):
        report = read_json(folder / "report.json")
        if not report["passed"] or report != read_json(HERE / name):
            raise ValueError(f"Unexpected result for {name}")
    # Keep the same locked TraceEvent version as the allocation analysis.
    build = managed / "analyzer"
    build.mkdir(exist_ok=True)
    shutil.copy(HERE / "allocations/Allocations.csproj", build)
    shutil.copy(HERE / "ClientStacks.cs", build)
    run("dotnet", "build", "-c", "Release", "-p:NuGetAudit=false", cwd=build)
    events = json.loads(capture("dotnet", build / "bin/Release/net10.0/Allocations.dll",
                                managed / "flat.nettrace", managed / "skew.nettrace"))
    for item in read_json(HERE / "client-stacks.json")["conditions"]["runs"]:
        windows = events[item["shape"]]["windows"]
        for window, sample in zip(windows, item["samples"], strict=True):
            if abs(window["ms"] - sample["ms"]) > 10:
                raise ValueError("Trace and rebuild disagree")
    traces = {}
    for item in report["conditions"]["runs"]:
        name = item["shape"] + ("zero" if item["spinLimit"] == 0 else "default")
        traces[name] = [native(instruments / f"{name}{i}.trace") for i in (1, 2)]
    paths = ("client-stacks.json", "native-stacks.json", "ClientStacks.cs", "summarize_stacks.py")
    result = dict(inputs={p: sha(HERE / p) for p in paths}, managed=events, native=traces)
    output.write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("managed", type=Path)
    parser.add_argument("instruments", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    analyze(args.managed.resolve(), args.instruments.resolve(), args.output)
