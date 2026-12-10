"""Compare stop rules on observed prefixes without extrapolating a participant's next action."""

import argparse
import csv
import gzip
import json
from pathlib import Path

from budget import CALIBRATION, GROWTH, ORIGINAL, Meter
from cohesive_evals.evidence import sha
from transcripts import ROOT, write_csv


def inventory():
    """Reuse reviewed transcript manifests, preserving distinct pilot and workspace labels."""
    with (ROOT / "transcripts/sessions.csv").open() as stream:
        for row in csv.DictReader(stream):
            yield row["cohort"], row
    for pilot in ("environment-01", "discovery-01"):
        for row in json.loads((ROOT / pilot / "report.json").read_bytes())["sessions"]:
            yield pilot, row


def compare(pilot, row):
    """Replay all updates, checking the original stop and charge against the archived report."""
    path = ROOT.parents[1] / row["trace"]
    if sha(path) != row["sha256"]:
        raise ValueError(f"Transcript drift at {path}")
    gross, cached, growth = Meter(ORIGINAL), Meter(CALIBRATION), Meter(GROWTH)
    cold, warm = Meter(GROWTH), Meter(GROWTH)
    # Smaller thresholds and an output-only rule show sensitivity on the very same prefix.
    crossings = dict(growth40k=None, growth50k=None, output15k=None)
    with gzip.open(path) as stream:
        for raw in stream:
            event = json.loads(raw)
            if event["method"] != "thread/tokenUsage/updated":
                continue
            usage = event["params"]["tokenUsage"]
            for meter in (gross, cached, growth):
                meter.update(usage["total"], usage["last"])
            # Change only cache labels, keeping the same input and output at every boundary.
            for shadow, hit in ((cold, False), (warm, True)):
                total, last = usage["total"], usage["last"]
                shadow.update(dict(total, cachedInputTokens=total["inputTokens"] if hit else 0),
                              dict(last, cachedInputTokens=last["inputTokens"] if hit else 0))
                if shadow.summary() != growth.summary():
                    raise ValueError(f"Cache-dependent growth at {path}")
            for key, reached in (("growth40k", growth.charged >= 40_000),
                                 ("growth50k", growth.charged >= 50_000),
                                 ("output15k", growth.usage["outputTokens"] >= 15_000)):
                if reached and crossings[key] is None:
                    crossings[key] = growth.updates
    actual = gross if pilot == "historical" else cached
    if (cached.charged != int(row["counted"]) or actual.updates != int(row["updates"])
            or actual.crossing != (actual.updates if row["stop"] == "token-budget" else None)):
        raise ValueError(f"Original meter mismatch at {path}")
    return dict(pilot=pilot, profile=row["cohort"], task=row["task"], arm=row["arm"], stop=row["stop"],
                updates=actual.updates, gross=gross.charged, uncachedPlusOutput=cached.charged,
                output=growth.usage["outputTokens"], growthPlusOutput=growth.charged,
                gross100k=gross.crossing, uncached60k=cached.crossing, growth60k=growth.crossing,
                **crossings, trace=row["trace"])


def replay():
    """Require a unique transcript per row, even across experiments on the same task."""
    rows = [compare(pilot, row) for pilot, row in inventory()]
    if len({row["trace"] for row in rows}) != len(rows):
        raise ValueError("Duplicate archived trace")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    write_csv(parser.parse_args().output, replay())
