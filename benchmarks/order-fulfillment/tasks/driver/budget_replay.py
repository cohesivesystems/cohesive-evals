"""Compare stop rules on observed prefixes without extrapolating a participant's next action."""

import argparse
import csv
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from cohesive_evals.harness.budget import CALIBRATION, GROWTH, ORIGINAL, OUTPUT, Meter, token_updates
from cohesive_evals.evidence import read_json, sha
from transcripts import ROOT, write_csv


def inventory():
    """Reuse reviewed transcript manifests, preserving distinct pilot and workspace labels."""
    with (ROOT / "transcripts/sessions.csv").open() as stream:
        for row in csv.DictReader(stream):
            yield row["cohort"], row
    for pilot in ("environment-01", "discovery-01"):
        for row in read_json(ROOT / pilot / "report.json")["sessions"]:
            yield pilot, row


def compare(pilot, row):
    """Replay all updates, checking the original stop and charge against the archived report."""
    path = ROOT.parents[1] / row["trace"]
    if sha(path) != row["sha256"]:
        raise ValueError(f"Transcript drift at {path}")
    gross, cached, growth = Meter(ORIGINAL), Meter(CALIBRATION), Meter(GROWTH)
    cold, warm = Meter(GROWTH), Meter(GROWTH)
    alternatives = dict(growth40k=Meter(replace(GROWTH, limit=40_000)),
                        growth50k=Meter(replace(GROWTH, limit=50_000)),
                        output15k=Meter(OUTPUT))
    for total, last in token_updates(path):
        for meter in (gross, cached, growth, *alternatives.values()):
            meter.update(total, last)
        # Use the verified request counters. A repeated notification can omit last.
        request = growth.delta
        for shadow, hit in ((cold, False), (warm, True)):
            shadow.update(dict(total, cachedInputTokens=total["inputTokens"] if hit else 0),
                          dict(request, cachedInputTokens=request["inputTokens"] if hit else 0))
            if shadow.summary() != growth.summary():
                raise ValueError(f"Cache-dependent growth at {path}")
    actual = gross if pilot == "historical" else cached
    if (cached.charged != int(row["counted"]) or actual.updates != int(row["updates"])
            or actual.crossing != (actual.updates if row["stop"] == "token-budget" else None)):
        raise ValueError(f"Original meter mismatch at {path}")
    return dict(pilot=pilot, profile=row["cohort"], task=row["task"], arm=row["arm"], stop=row["stop"],
                updates=actual.updates, gross=gross.charged, uncachedPlusOutput=cached.charged,
                output=growth.usage["outputTokens"], growthPlusOutput=growth.charged,
                gross100k=gross.crossing, uncached60k=cached.crossing, growth60k=growth.crossing,
                **{key: meter.crossing for key, meter in alternatives.items()}, trace=row["trace"])


def replay():
    """Require a unique transcript per row, even across experiments on the same task."""
    rows = [compare(pilot, row) for pilot, row in inventory()]
    if len({row["trace"] for row in rows}) != len(rows):
        raise ValueError("Duplicate archived trace")
    return rows


def check_archive():
    """Audit every archived prefix and require byte-for-byte agreement with the frozen CSV."""
    rows = replay()
    with TemporaryDirectory() as tmp:
        actual = Path(tmp) / "sessions.csv"
        write_csv(actual, rows)
        if actual.read_bytes() != (ROOT / "budget-replay/sessions.csv").read_bytes():
            raise ValueError("Replayed budget results differ from the frozen report")
    print(f"Verified {len(rows)} sessions and {sum(row['updates'] for row in rows)} updates.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Verify the frozen report without overwriting it")
    mode.add_argument("output", type=Path, nargs="?")
    args = parser.parse_args()
    if args.check:
        check_archive()
    else:
        write_csv(args.output, replay())
