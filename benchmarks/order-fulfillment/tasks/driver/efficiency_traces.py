"""Measure discovery activity from verified local GPT streams and public redacted shell records."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import re
from statistics import mean
import tempfile

from author_typescript import audit_events
from cohesive_evals.evidence import dump, read_json, sha, trace_events
from matched_durability import DURABLE, EFFICIENCY, TEMPORAL_NET, TRUSTED
from matched_report import EXTENDED, PROVIDERS

# Search only known public SDK names. No commands, output, identifiers or model text are exported.
TERMS = ("SDK-INDEX", "DURABLE-EXAMPLE", "brief.sh", "docs/", "Cohesive.Adapters.AspNet",
         "Cohesive.Adapters.DurableTask", "Cohesive.Processes", "Cohesive.Identity",
         "Cohesive.Storage", "Temporalio", "dotnet build", "dotnet run")
APIS = ("AddAcceptedProcessAuthorization", "AddFixedRequestIdentity", "IdentityServiceInvocationAuthorization",
        "AddCohesiveDurableTaskServices", "AcceptedProcessResponses", "MapServiceAcceptedProcess",
        "TemporalClient.ConnectAsync", "TemporalWorker", "ExecuteActivityAsync")


def commands(events):
    """Yield only completed shell items, ignoring all non-command events."""
    for event in events:
        if event["method"] == "item/completed":
            item = event["params"]["item"]
            if item["type"] == "commandExecution":
                yield item


def raw_summary(folder, stream):
    """Verify the public projection, then count fixed patterns in local GPT calls without storing text."""
    with tempfile.TemporaryDirectory() as tmp:
        projection = Path(tmp) / "events"
        audit_events(stream, projection)
        if projection.read_bytes() != gzip.decompress((folder / "events.jsonl.gz").read_bytes()):
            raise ValueError(f"Trace mismatch for {folder}")
    hits = Counter()
    output = Counter()
    for item in commands(map(json.loads, stream.read_text().splitlines())):
        prefix = item["command"].partition("<<")[0]
        hits.update(term for term in TERMS if term in prefix)
        in_log = False
        for line in (item.get("aggregatedOutput") or "").splitlines(keepends=True):
            in_log = bool(re.match(r"^(info|warn|fail|dbug|crit|trce):", line) or
                          (in_log and line.startswith("      ")))
            if re.search(r"\b(?:error|warning) [A-Z]+[0-9]+:", line):
                key = "diagnostics"
            elif in_log:
                key = "runtime"
            elif "docs/" in prefix or "DURABLE-EXAMPLE" in prefix:
                key = "guideOrExampleCalls"
            else:
                key = "other"
            output[key] += len(line.encode())
    return dict(traceSha256=sha(folder / "events.jsonl.gz"), mentions=dict(hits), outputBytes=dict(output))


def archived(folder):
    """Aggregate redacted shell lengths and explicit API references in added application lines."""
    sizes = [i["outputBytes"] for i in commands(trace_events(folder / "events.jsonl.gz"))]
    source = []
    application = False
    for line in (folder / "submission.patch").read_text().splitlines():
        if line.startswith("+++ "):
            application = line.startswith("+++ b/src/") and line.endswith(".cs")
        elif line.startswith("+") and application:
            source.append(line[1:].strip())
    echo = (TRUSTED / "DURABLE-EXAMPLE/Program.cs").read_text().splitlines()
    sample = {s.strip() for s in echo if len(s.strip()) >= 30 and not s.startswith(("using ", "//"))}
    body = "\n".join(source)
    return dict(session=str(folder.relative_to(DURABLE)), patchSha256=sha(folder / "submission.patch"),
                traceSha256=sha(folder / "events.jsonl.gz"), calls=len(sizes), missing=sizes.count(None),
                visible=sum(n for n in sizes if n is not None), over6000=sum((n or 0) > 6000 for n in sizes),
                largest=max((n or 0 for n in sizes), default=0),
                echoLines=len(sample.intersection(source)), APIs=[key for key in APIS if key in body])


def baseline():
    """Join the earlier six Temporal and six trusted Cohesive turns to redacted discovery counters."""
    return [archived(root / f"{provider}{turn}") for root in (EXTENDED / TEMPORAL_NET, TRUSTED / "trusted")
            for provider in PROVIDERS for turn in (1, 2, 3)]


def volume_table(rows):
    """Compare observed output by model and condition without imputing missing lengths."""
    lines = ["# Observed shell output", "", "Means cover three trials. Missing counts are totals. "
             "See the [method](README.md) for truncation and missing data.", "",
             "| Configuration | Model | Mean calls | Mean visible bytes | Missing | Largest observed |",
             "| --- | --- | ---: | ---: | ---: | ---: |"]
    for key in dict.fromkeys(r["configuration"] for r in rows):
        for provider, label in PROVIDERS.items():
            group = [archived(EFFICIENCY / r["session"]) for r in rows
                     if r["provider"] == provider and r["configuration"] == key]
            lines.append(f'| {key} | {label} | {mean(r["calls"] for r in group):.1f} '
                         f'| {mean(r["visible"] for r in group):,.0f} | {sum(r["missing"] for r in group)} '
                         f'| {max(r["largest"] for r in group):,} |')
    return "\n".join(lines) + "\n"


def main():
    """Regenerate public measurements, optionally checking original local GPT traces by directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, nargs=2, metavar=("TEMPORAL", "COHESIVE"))
    args = parser.parse_args()
    dump(EFFICIENCY / "baseline.json", baseline())
    if args.raw:
        data = {}
        for root, local, prefix in ((EXTENDED / TEMPORAL_NET, args.raw[0], ""),
                                    (TRUSTED / "trusted", args.raw[1], "trusted-")):
            for turn in (1, 2, 3):
                folder = root / f"gpt{turn}"
                stream = local / f"{prefix}gpt{turn}/session/events.jsonl"
                data[str(folder.relative_to(DURABLE))] = raw_summary(folder, stream)
        dump(EFFICIENCY / "gpt-signals.json", data)
    if (EFFICIENCY / "sessions.json").exists():
        (EFFICIENCY / "volume.md").write_text(volume_table(read_json(EFFICIENCY / "sessions.json")))


if __name__ == "__main__":
    main()
