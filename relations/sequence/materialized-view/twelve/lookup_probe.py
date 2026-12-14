"""Capture actual reverse scans and heap WAL for verified 100K-load facility changes."""
import argparse
import json
from pathlib import Path
import shutil

from compare import HERE, pilot
from persistence import prepare, rebuild
from scale import history
from typescript_compare import substitute
from cohesive_evals.evidence import read_json, sha
from cohesive_evals.postgres import verification_run
from cohesive_evals.runtime import capture


def instrument(folder):
    """Add session-local probes and post-history controls to the disposable scale scorer."""
    scorer = folder / "scorer"
    shutil.copy(HERE / "Scale.cs", scorer / "Program.cs")
    for name in ("GenerationProbe.cs", "RebuildCosts.cs", "LookupProbe.cs"):
        shutil.copy(HERE / name, scorer)
    substitute(scorer / "Program.cs",
               ("var probe = new GenerationProbe", """var inspect = new LookupProbe(sql);
await inspect.Initialize();
using var log = new StreamWriter(args[2] + ".plans") { AutoFlush = true };
bool control = false;
var probe = new GenerationProbe"""),
               ("    long start =", "    if (key != null) await inspect.Begin();\n    long start ="),
               ("    object trace =", """    if (key != null)
        log.WriteLine(JsonSerializer.Serialize(await inspect.End(mode, expected)));
    object trace ="""),
               ("    Console.WriteLine(JsonSerializer.Serialize(new { mode, key", """    if (control) return;
    Console.WriteLine(JsonSerializer.Serialize(new { mode, key"""))
    with (scorer / "Program.cs").open("a") as stream:
        stream.write("""
control = true;
var target = skew ? sizes[^1].id : sizes[0].id;
await Measure("repeat", target);
await Exec("analyze cohesive_root_dependencies");
await Measure("analyzed", target);
await Exec("checkpoint");
await Measure("checkpoint", target);
await Measure("again", target);
""")


def summarize(record):
    """Retain representative plans plus every page's access path and buffer counters."""
    pages = record.pop("reverse")
    writes = [p["Plan"] for p in record.pop("writes")]
    keep = {0, len(pages) // 2, len(pages) - 2, len(pages) - 1}
    scans = []
    for index, page in enumerate(pages):
        root = page["Plan"]
        nodes = list(walk(root))
        indexes = [node["Index Name"] for node in nodes if "Index Name" in node]
        scans.append(dict(page=index, indexes=indexes, rows=root["Actual Rows"],
                          hits=root["Shared Hit Blocks"], reads=root["Shared Read Blocks"],
                          removed=sum(node.get("Rows Removed by Filter", 0) for node in nodes)))
    fields = ("WAL Records", "WAL FPI", "WAL Bytes", "Conflicting Tuples", "Rows Removed by Conflict Filter")
    return dict(**record, scans=scans, examples=[p for i, p in enumerate(pages) if i in keep],
                totals={field: sum(p.get(field, 0) for p in writes) for field in fields}, writeExample=writes[0])


def walk(node):
    """Visit every child plan without summing overlapping node-level buffer counters."""
    yield node
    for child in node.get("Plans", []):
        yield from walk(child)


def measure(output, sdk):
    """Rebuild both key distributions and verify the earlier workload inputs before inspection."""
    baseline = read_json(HERE / "scale.json")["conditions"]
    for path, digest in baseline["inputs"].items():
        if sha(HERE / path) != digest:
            raise ValueError(f"Changed scale fixture {path}")
    grouped = read_json(HERE / "children-comparison.json")["conditions"]["groupedSource"]
    options = ("-c", "shared_preload_libraries=pg_stat_statements", "-c", "pg_stat_statements.track_planning=on")
    with verification_run(output, "lookup", pilot.VerdictError, server_args=options) as session, \
            pilot.mongo(session) as (port, image):
        session.condition = "build"
        prepare(output, sdk, baseline["revision"], grouped)
        folder = output / "candidate"
        instrument(folder)
        rebuild(folder, "lookup")
        statements = {}
        runs = []
        for shape in ("flat", "skew"):
            data = history(session, port, output, 100000, shape, 3, statements)
            lines = (folder / f"{shape}100000.plans").read_text().splitlines()
            probes = [summarize(json.loads(line)) for line in lines]
            if len(probes) != 13:
                raise ValueError("Missing control")
            runs.append(dict(shape=shape, probes=probes, samples=data["samples"]))
        paths = ("lookup_probe.py", "LookupProbe.cs", "scale.json")
        session.report(dict(revision=baseline["revision"], mongoImageId=image, dotnet=capture("dotnet", "--version"),
                            inputs={p: sha(HERE / p) for p in paths}, statements=list(statements), runs=runs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("sdk", type=Path)
    args = parser.parse_args()
    measure(args.output.resolve(), args.sdk.resolve())
