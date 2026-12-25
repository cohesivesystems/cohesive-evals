"""Verify private checkpoint receipts and report separate final and retained test outcomes."""
import json
from pathlib import Path
import re
import sys

import paired_navigation as campaign
from controls import HERE, read_json, record
from outcomes import complete_reads, execute, milestones, passed
from passing_source import files, scan_receipt, source_identity
from summarize import summarize, trace_events, write_tables


def audit(session, events):
    """Require one matching source digest per receipt in chronological order."""
    captures = sorted((session / "passes").glob("pass-*"))
    actions = [event["params"]["item"] for event in events if event["method"] == "item/completed"]
    successes = [item for item in actions if scan_receipt(item)]
    for directory, item in zip(captures, successes, strict=True):
        expected = dict(action=item["id"], completed=item["completedAtMs"],
                        scans=scan_receipt(item), digest=source_identity(directory / "work"))
        if read_json(directory / "receipt.json") != expected:
            raise ValueError("Checkpoint receipt mismatch")
    return captures, actions


def restore(root, slot, label, folder, work):
    """Replay on a fresh store once per source and keep process failures separate."""
    path = root / f"{label}-{slot}.json"
    digest = source_identity(work) if work else None
    if path.exists():
        result = read_json(path)
        if result["digest"] != digest or result["slot"] != slot:
            raise ValueError("Replay input changed")
        return result
    outcome, scans = "no-receipt", None
    if work:
        process = execute(folder, work, True)
        (root / f"{label}-{slot}.log").write_text(process.stdout + process.stderr)
        scans = passed(process.returncode, process.stdout)
        failures = {2: "missing-or-ambiguous", 3: "build", 4: "suite", 5: "scan-report", 6: "scan-budget"}
        if not scans and process.returncode not in failures:
            raise RuntimeError(f"Unexpected replay exit {process.returncode}")
        outcome = "passed" if scans else failures[process.returncode]
    result = dict(slot=slot, outcome=outcome, scans=scans, dll=False, digest=digest)
    record(path, result)
    print(slot, label, outcome, scans, flush=True)
    return result


def navigation_pages(actions):
    """Count complete CLI navigation responses in mixed shell output, excluding truncated pages."""
    sizes = []
    for action in actions:
        if action["type"] != "commandExecution" or "cohesive navigate" not in action["command"]:
            continue
        output = action.get("aggregatedOutput") or ""
        for match in re.finditer(r'\{"snapshot":', output):
            try:
                page, _ = json.JSONDecoder().raw_decode(output[match.start():])
            except json.JSONDecodeError:
                continue
            if str(page.get("scope", "")).startswith("Host source snapshot") and isinstance(page.get("items"), list):
                sizes.append(len(page["items"]))
    return dict(cliPages=len(sizes), emptyPages=sizes.count(0),
                firstPageHits=sizes[0] if sizes else None)


def build_feedback(actions):
    """Count visible compiler feedback separately from the authoritative suite replays."""
    states = []
    for action in actions:
        if action["type"] == "commandExecution":
            states.extend(re.findall(r"^LATE_BUILD (passed|failed|timeout|missing-project)\b",
                                     action.get("aggregatedOutput") or "", re.MULTILINE))
    return dict(lateBuilds=len(states), latePassed=states.count("passed"), lateFailed=states.count("failed"),
                lateMissing=states.count("missing-project"), lateTimeout=states.count("timeout"))


def inspect_slot(root, slot, replay=False):
    """Verify frozen evidence before joining receipt timing, source reads and navigation use."""
    item = list(campaign.schedule(root))[slot]
    folder = root / item["condition"]
    session = folder / "runs" / item["id"]
    saved = folder / "frozen" / item["id"]
    if not (saved / "metrics.json").is_file():
        raise ValueError("Await frozen grade")
    events = list(trace_events(saved / "events.jsonl.gz"))
    captures, actions = audit(session, events)
    work = session / "work"
    last = captures[-1] / "work" if captures else None
    if not replay and not all((root / f"{label}-{slot}.json").exists() for label in ("tests", "last")):
        raise ValueError("Missing replay")
    final = restore(root, slot, "tests", folder, work)
    retained = restore(root, slot, "last", folder, last)
    # A first receipt might be a smoke test. Verify its own tree as well.
    first = retained
    if len(captures) > 1 and source_identity(captures[0] / "work") != retained["digest"]:
        if not replay and not (root / f"first-{slot}.json").exists():
            raise ValueError("Missing first replay")
        first = restore(root, slot, "first", folder, captures[0] / "work")
    result = milestones(events)
    result.update(navigation_pages(actions))
    if (root / "repair.json").exists():
        from repair_evidence import audit_repair
        result.update(audit_repair(session, events, read_json(saved / "session.json"), final))
    if (root / "conditional.json").exists():
        from conditional_metrics import outcomes
        result.update(outcomes(folder, session, read_json(saved / "session.json")))
    result.update(complete_reads(events, folder / "trees" / campaign.prior.CS / "work"))
    changed = None
    if last:
        before = files(last)
        after = {key: value for key, value in files(work).items()
                 if not set(Path(key).parts).intersection({"bin", "obj", ".git", "__pycache__"})}
        changed = sum(before.get(key) != after.get(key) for key in before.keys() | after.keys())
    if (root / "verification.json").exists():
        result.update(build_feedback(actions))
        result["lateTestFiles"] = None
        if last:
            result["lateTestFiles"] = sum(before.get(key) != after.get(key)
                                          for key in before.keys() | after.keys() if key.startswith("tests/"))
    cli = sum(bool(re.search(r"\bcohesive\s+navigate\b", action["command"]))
              for action in actions if action["type"] == "commandExecution")
    mcp = sum(action.get("tool") == "navigate" for action in actions if action["type"] == "mcpToolCall")
    return dict(result, firstReplay=first["outcome"], firstReplayScans=first["scans"],
                cliSignal=cli, mcpNavigate=mcp, receipts=len(captures), changedFiles=changed,
                replayScans=final["scans"], retained=retained["outcome"], retainedScans=retained["scans"])


def report(root):
    """Publish aggregate columns only after official metrics and private replays reconcile."""
    from types import SimpleNamespace
    comparison = SimpleNamespace(schedule=lambda: campaign.schedule(root), rows=campaign.rows,
                                 ARMS={key: (key, campaign.prior.CS) for key in campaign.conditions(root)},
                                 BUDGET=campaign.BUDGET)
    rows, activities = summarize(root, comparison)
    for row in rows:
        row.update(inspect_slot(root, row["slot"]))
        row["inspection"] = sum(part["charged"] for part in activities
                                if part["slot"] == row["slot"] and part["activity"] == "inspect")
    directory = HERE
    if "archive" in read_json(root / "pins.json"):
        directory = HERE.parent / "publication-ranked-451"
    if "verification" in read_json(root / "pins.json"):
        directory = HERE.parent / "publication-verify-460"
    if "repair" in read_json(root / "pins.json"):
        directory = HERE.parent / "publication-repair-463"
    if "conditional" in read_json(root / "pins.json"):
        directory = HERE.parent / "publication-conditional-467"
    write_tables(directory, rows, activities)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2] == "report":
        report(root)
    elif sys.argv[2] == "replay":
        for slot in sys.argv[3:]:
            inspect_slot(root, int(slot), True)
    else:
        raise ValueError("Expected replay or report")
