"""Replay distinct #410 lookup symbols against pinned metadata and check complete signature parity."""
from collections import Counter
import csv
from functools import cache
from itertools import batched
import json
from pathlib import Path
import re
import subprocess
import sys

from cohesive_evals.evidence import sha, trace_events
from author_session import tool_digest

PRIOR = Path(__file__).resolve().parent.parent / "publication-entry-410"


def requests(events):
    """Extract symbol arguments only, never execute archived commands or reuse their paths."""
    for event in events:
        if event["method"] != "item/completed":
            continue
        action = event["params"]["item"]
        if action["type"] == "commandExecution":
            yield from re.findall(r"\bcohesive lookup ([A-Za-z_][\w.]*)", action["command"].partition("<<")[0])
        if action["type"] == "mcpToolCall" and action["tool"] == "lookup":
            yield action["arguments"]["symbol"]


@cache
def call(work, cli, command, symbols, offset):
    """Read one full CLI response and its UTF-8 payload size, propagating lookup errors."""
    args = ["dotnet", cli, command, symbols, "--offset", str(offset)]
    if command == "lookup":
        args.extend(["--limit", "10"])
    data = subprocess.check_output(args, cwd=work, timeout=60).strip()
    return json.loads(data), len(data)


def members(groups):
    """Preserve multiplicity, package identity, namespace and optional status for all overloads."""
    return Counter((g["package"], g["version"], g["namespace"], g["optional"], sig)
                   for g in groups for sig in (g["signatures"] if "signatures" in g else [g["signature"]]))


def compare(work, old, new, names):
    """Require equivalent pages and guidance before counting calls and bytes."""
    counts = Counter()
    for batch in batched(names, 8):
        pending = list(batch)
        offset = 0
        while pending:
            result, size = call(work, new, "lookup-many", ",".join(pending), offset)
            counts.update(batchCalls=1, batchBytes=size)
            if len(set(result["guidance"])) != len(result["guidance"]):
                raise ValueError("Duplicate guidance")
            more = []
            for name, page in zip(pending, result["symbols"], strict=True):
                single, length = call(work, old, "lookup", name, offset)
                index = page["guidanceIndex"]
                guide = result["guidance"][index] if index is not None else None
                if (page["symbol"] != name or single["total"] != page["total"]
                        or single["nextOffset"] != page["nextOffset"] or single.get("guidance") != guide
                        or members(single["items"]) != members(page["groups"])):
                    raise ValueError(f"Parity failed for {name} at {offset}")
                counts.update(singleCalls=1, singleBytes=length, hits=len(single["items"]),
                              missing=int(single["total"] == 0))
                if page["nextOffset"] is not None:
                    if page["nextOffset"] != offset + 10:
                        raise ValueError("Invalid pagination")
                    more.append(name)
            pending = more
            offset += 10
    return counts


def replay(root, cli):
    """Validate #410 inputs and replay each session in first-seen order."""
    pins = json.loads((PRIOR / "pins.json").read_text())
    work = root / "standard/trees/cohesive-mcp/work"
    tools = root / "standard/tools"
    if tool_digest(work) != pins["tree"] or tool_digest(tools) != pins["overviewTools"]:
        raise ValueError("Changed archived inputs")
    old = tools / "Cohesive.Sdk.Cli/Cohesive.Sdk.Cli.dll"
    with (PRIOR / "results.csv").open() as stream:
        grades = list(csv.DictReader(stream))
    for item, grade in zip(json.loads((PRIOR / "order.json").read_text()), grades, strict=True):
        saved = root / item["condition"] / "frozen" / item["id"]
        if sha(saved / "submission.patch") != grade["patch"]:
            raise ValueError("Changed submission")
        # The conservative variant groups only names first requested in the same tool action.
        queries = []
        symbols = {}
        local = Counter()
        for event in trace_events(saved / "events.jsonl.gz"):
            names = list(requests([event]))
            queries.extend(names)
            fresh = [name for name in dict.fromkeys(names) if name not in symbols]
            if fresh:
                local.update(compare(work, old, cli, fresh))
                symbols.update(dict.fromkeys(fresh))
        totals = compare(work, old, cli, symbols)
        for key in ("singleCalls", "singleBytes", "hits", "missing"):
            if local[key] != totals[key]:
                raise ValueError("Inconsistent baseline")
        yield dict(slot=grade["slot"], condition=item["condition"], requests=len(queries),
                   distinct=len(symbols), actionCalls=local["batchCalls"], actionBytes=local["batchBytes"], **totals)


if __name__ == "__main__":
    results = list(replay(Path(sys.argv[1]), Path(sys.argv[2]).resolve()))
    writer = csv.DictWriter(sys.stdout, fieldnames=results[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(results)
