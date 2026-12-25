"""Measure requests for clone permissions, detailed signatures and template instructions."""
from pathlib import Path
import re
import sys

import defaults
from adoption import adoption
from report import report, trace_events


def count(events):
    """Count literal requests separately from visible hints. Ignore shell heredoc content."""
    cli = mcp = detailed = 0
    hint = generated = restore_failure = False
    for event in events:
        if event["method"] != "item/completed":
            continue
        item = event["params"]["item"]
        if item["type"] == "commandExecution":
            command = item["command"].partition("<<")[0]
            output = item.get("aggregatedOutput") or ""
            if "dotnet new cohesive-publication-test" in command and "created successfully" in output:
                generated = True
            if re.search(r"tests/.*?\.csproj : error NU1101: .*?Microsoft\.Extensions", output):
                restore_failure = True
            cli += len(re.findall(r"\bcohesive\s+cloning\b", command))
            detailed += len(re.findall(r"\bcohesive\s+lookup\b[^;|&\n]*--detailed(?:[ =]true)?\b", command))
            if re.search(r"\bcohesive\s+(lookup|snippet|learn|find)\b", command):
                hint |= "dotnet new cohesive-publication-test" in output
        elif item["type"] == "mcpToolCall":
            mcp += int(item["tool"] == "cloning")
            if item["tool"] == "lookup" and item["arguments"].get("detailed"):
                detailed += 1
            if item["tool"] in {"lookup", "lookup_many", "learn"}:
                hint |= "dotnet new cohesive-publication-test" in str(item.get("result"))
    return dict(cloningCli=cli, cloningMcp=mcp, detailed=detailed, templateHint=hint,
                templateCreated=generated, testRestoreError=restore_failure)


def features(folder, item, events):
    """Extend previous measurements without changing the frozen attribution rules."""
    return dict(adoption(folder, item, events), **count(trace_events(events)))


if __name__ == "__main__":
    report(Path(sys.argv[1]), defaults.HERE, campaign=defaults, adoption=features)
