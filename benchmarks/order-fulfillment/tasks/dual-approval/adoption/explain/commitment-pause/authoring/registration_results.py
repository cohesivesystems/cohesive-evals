"""Reconcile first grades, report visibility and matched production edits without exposing raw traces."""
import argparse
import gzip
import json
from pathlib import Path
import re
import subprocess
from unittest.mock import patch

import verify_pause as pause

from cohesive_evals.evidence import dump, read_json, sha
from discover_check import screen
from measure import metrics
from registration_trial import DATA, ORIGINAL, ORDER, assignment
from repeat import report
from trial import tool_digest


def changes(starter, work, names):
    """Count git zero-context edit regions and line churn by file against the actual starter."""
    rows = {}
    for name in names:
        if name.startswith("artifacts/"):
            continue
        before, after = starter / name, work / name
        kind = "modified" if before.exists() and after.exists() else "added" if after.exists() else "removed"
        diff = subprocess.run(["git", "diff", "--no-index", "--no-color", "--no-ext-diff", "-U0",
                               "--", before if before.exists() else "/dev/null",
                               after if after.exists() else "/dev/null"], capture_output=True, check=False)
        if diff.returncode != 1 or b"Binary files " in diff.stdout:
            raise ValueError(f"Expected a text change for {name}")
        hunks = re.findall(rb"^@@ -[0-9]+(?:,([0-9]+))? [+][0-9]+(?:,([0-9]+))? @@", diff.stdout, re.M)
        rows[name] = dict(kind=kind, regions=len(hunks), added=sum(int(a or 1) for _, a in hunks),
                          removed=sum(int(d or 1) for d, _ in hunks))
    return rows


def signals(folder, row):
    """Find complete preflight reports, leaving actual command intent and follow-up to review."""
    items = []
    usage = metrics(folder, observe_command=items.append)
    if usage["trace"] != row["trace"]:
        raise ValueError("Trace mismatch")
    reports = []
    for ordinal, item in enumerate(items, 1):
        for line in (item.get("aggregatedOutput") or "").splitlines():
            if line.startswith("cohesive.check/v1 "):
                source = "application"
                raw = line.split(" ", 1)[1]
            elif line.startswith('{"build":'):
                source = "cli"
                raw = line
            else:
                continue
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                # A truncated report is a manual lead only.
                continue
            checks = parsed.get("checks") if isinstance(parsed, dict) else parsed
            if isinstance(checks, list) and checks:
                results = {check["name"]: check["code"] or check["status"] for check in checks}
                reports.append(dict(command=ordinal, source=source, checks=results))
    return reports


def measure(root, row):
    """Recheck trace, tree and patch identity before associating elapsed time and change scope."""
    slot = row["slot"]
    frozen = root / "frozen" / slot
    work = root / "candidates" / slot
    if tool_digest(work) != row["tree"] or sha(frozen / "submission.patch") != row["patch"]:
        raise ValueError(f"Different tree or submission for {slot}")
    return dict(trace=row["trace"], seconds=read_json(frozen / "session.json")["elapsedSeconds"],
                files=changes(root / "starter", work, row["changed"]), reports=signals(frozen, row))


def archive(root, slot, destination):
    """Separate the generated snapshot and normalize blank context in the public text copy."""
    raw = (root / "frozen" / slot / "submission.patch").read_bytes()
    start = b"--- a/artifacts/development.json\n"
    if start in raw:
        begin = raw.index(start)
        end = raw.find(b"\n--- ", begin)
        end = end + 1 if end >= 0 else len(raw)
        (destination / f"{slot}.export.patch.gz").write_bytes(gzip.compress(raw[begin:end], mtime=0))
        raw = raw[:begin] + raw[end:]
    public = b"".join(b"\n" if line == b" \n" else line for line in raw.splitlines(keepends=True))
    (destination / f"{slot}.patch").write_bytes(public)


def other_warehouse(work, archive, previous, destination, *, recheck_first=False):
    """Probe control on a fresh second site in isolation, outside the original grade directory."""
    if destination.exists():
        raise FileExistsError(destination)
    original = pause.Pause.reserve

    def reserve(case, path, expected=pause.ACCEPTED, client=None):
        """On the other host only, exercise local control before the first successful reservation."""
        if client and client.port == 5090:
            # The reviewer token always names the local site. Remote names the other site.
            pause.sql(case.db, f"""INSERT INTO {pause.MEMBER} (actor,scope_kind,scope_id,active,capabilities)
                VALUES ('remote','demo','other',true,ARRAY['fulfillment.read','fulfillment.control'])
                ON CONFLICT (actor,scope_kind,scope_id)
                DO UPDATE SET active=true,capabilities=excluded.capabilities""")
            pause.equal("other.pause", pause.DONE, client.request("remote", pause.CONTROL + "pause", {}))
            original(case, path, pause.CONFLICT, client)
            pause.equal("other.resume", pause.DONE, client.request("remote", pause.CONTROL + "resume", {}))
            if recheck_first:
                # Resuming the new warehouse must leave the first one paused.
                original(case, path, pause.CONFLICT)
        return original(case, path, expected, client)

    # Run the existing upgrade and cross-host sequence, with a single additional interaction.
    with patch.object(pause.Pause, "reserve", reserve):
        pause.grade(work, archive, previous, destination, ["control.scope"])
    return read_json(destination / "control.scope.json")


def main():
    """Verify the existing assignment, grade records and private session archive before publication."""
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "prior", "archive", "previous", "binary", "destination"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    pins = assignment(args)
    if pins != read_json(DATA / "pins.json"):
        raise ValueError("Assignment changed")
    old = read_json(ORIGINAL / "results.json")
    if tool_digest(args.prior / "starter") != read_json(ORIGINAL / "pins.json")["starter"]:
        raise ValueError("Previous starter changed")
    rows = []
    comparison = {}
    for before, slot in zip(old, ORDER, strict=True):
        if slot != before["slot"]:
            raise ValueError("Mismatched comparison order")
        row = report(args, slot, pins)
        row["signals"] = screen(args.root / "frozen" / slot, row["trace"])
        comparison[slot] = dict(previous=measure(args.prior, before), current=measure(args.root, row))
        rows.append(row)
    destination = args.destination / "submissions"
    destination.mkdir(parents=True)
    for slot in ORDER:
        archive(args.root, slot, destination)
    dump(args.destination / "results.json", rows)
    dump(args.destination / "comparison.json", comparison)


if __name__ == "__main__":
    main()
