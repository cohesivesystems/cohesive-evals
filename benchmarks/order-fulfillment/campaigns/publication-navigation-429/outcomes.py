"""Reconcile observed test completions, restored replays and grades without exposing logs."""
from pathlib import Path
import re
import sys

import navigation
from navigation import HERE, BUDGET, read_json, record
from qualify_navigation import execute
from cohesive_evals.harness.budget import Meter, token_update
from summarize import measure, summarize, trace_events, write_tables

PASS = re.compile(r"^PUBLICATION_TEST passed scans=([0-9]+)$", re.MULTILINE)
COMMAND = re.compile(r"(?<![\w-])publication-test(?![\w-])")


def passed(code, output):
    """Require one runner receipt and a successful process within the task allowance."""
    matches = PASS.findall(output)
    if code == 0 and len(matches) == 1 and 0 < int(matches[0]) <= 48000:
        return int(matches[0])
    return None


def milestones(events):
    """Use the opening item clock and surrounding controller usage for the earliest valid receipt."""
    origin = events[0]["params"]["item"]
    if origin["type"] != "userMessage":
        raise ValueError("Missing clock origin")
    meter = Meter(BUDGET, require_last=True)
    result = dict(attempts=0, firstSeconds=None, preceding=None, following=None, firstScans=None,
                  missingRg=False, literalBrace=False, contractRead=False, template=False,
                  sourceCommands=0, sourceBytes=0, firstCommandSeconds=None)
    # This is a transcript signal, not proof of coverage. The #429 first successes
    # were also checked against the authored edit sequences before publication.
    delivery_check = False
    result["firstFiveSignal"] = False
    for event in events:
        update = token_update(event)
        if update:
            meter.update(*update)
            if result["firstScans"] and result["following"] is None:
                result["following"] = meter.charged
            continue
        if event["method"] != "item/completed":
            continue
        action = event["params"]["item"]
        if action["type"] != "commandExecution":
            continue
        text = action["command"]
        output = action.get("aggregatedOutput") or ""
        delivery_check |= "AssertDelivered(5)" in text
        result["missingRg"] |= "rg: not found" in output
        result["literalBrace"] |= bool(re.search(r"cat: .*\{.*\}.*No such file", output))
        result["contractRead"] |= "# Fulfillment service contract" in output
        result["template"] |= "Cohesive publication fixture smoke test" in output and "created successfully" in output
        if "namespace Fulfillment.Application;" in output or "WebApplication.CreateBuilder" in output:
            result["sourceCommands"] += 1
            result["sourceBytes"] += len(output.encode())
        if not COMMAND.search(text) or not re.search(r"^PUBLICATION_TEST ", output, re.MULTILINE):
            continue
        elapsed = (action["completedAtMs"] - origin["startedAtMs"]) / 1000
        if elapsed < 0:
            raise ValueError("Reversed clock")
        result["attempts"] += 1
        if result["firstCommandSeconds"] is None:
            result["firstCommandSeconds"] = elapsed
        scans = passed(action["exitCode"], output)
        if scans and result["firstScans"] is None:
            result.update(firstSeconds=elapsed, preceding=meter.charged, firstScans=scans,
                          firstFiveSignal=delivery_check)
    return result


def replay(root, slot):
    """Re-run the frozen participant on an independent prepared store and classify failures."""
    path = root / f"tests-{slot}.json"
    if path.exists():
        return
    item = list(navigation.schedule())[slot]
    folder = root / item["condition"]
    saved = folder / "frozen" / item["id"]
    if not (saved / "metrics.json").exists():
        raise ValueError("Await frozen submission")
    work = folder / "runs" / item["id"] / "work"
    result = execute(folder, work, item["condition"] == "guided")
    output = result.stdout + result.stderr
    (root / f"tests-{slot}.log").write_text(output)
    scans = passed(result.returncode, result.stdout)
    status = {2: "missing-or-ambiguous", 3: "build", 4: "suite", 5: "scan-report", 6: "scan-budget"}
    outcome = "passed" if scans else status[result.returncode]
    record(path, dict(slot=slot, outcome=outcome, scans=scans, dll=False))
    print(slot, outcome, scans, flush=True)


def complete_reads(events, starter):
    """Count exact original file bodies and estimate tokens in batches that returned them."""
    files = list((starter / "src/Fulfillment.Application").glob("*.cs"))
    bodies = {path.name: path.read_text() for path in files}
    hits = []

    def classify(item):
        """Keep non-source tool actions in a separate group to identify mixed requests."""
        if item["type"] not in {"commandExecution", "mcpToolCall", "fileChange"}:
            return None
        output = item.get("aggregatedOutput") or ""
        seen = [name for name, text in bodies.items() if text in output]
        hits.extend(seen)
        return "source" if seen else "other"

    totals = measure(events, classify, policy=BUDGET)["source"]
    return dict(wholeFiles=len(hits), distinctFiles=len(set(hits)),
                wholeFileBytes=sum(len(bodies[key].encode()) for key in hits),
                wholeFileBatchCharge=totals["uncached"] + totals["output"])


def report(root):
    """Join all reconciled activity totals with observed command outcomes and replay evidence."""
    grades, details = summarize(root, navigation)
    for row, item in zip(grades, navigation.schedule(), strict=True):
        folder = root / item["condition"]
        saved = folder / "frozen" / item["id"]
        events = list(trace_events(saved / "events.jsonl.gz"))
        row.update(milestones(events))
        row.update(complete_reads(events, folder / "trees" / navigation.prior.CS / "work"))
        test_files = (folder / "runs" / item["id"] / "work/tests").glob("*/*.cs")
        row["fiveDeliveryAssertion"] = any("AssertDelivered(5)" in p.read_text() for p in test_files)
        row["replayScans"] = read_json(root / f"tests-{row['slot']}.json")["scans"]
        row["inspection"] = sum(part["charged"] for part in details
                                if part["slot"] == row["slot"] and part["activity"] == "inspect")
    write_tables(HERE, grades, details)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if sys.argv[2] == "replay":
        for number in sys.argv[3:]:
            replay(root, int(number))
    elif sys.argv[2] == "report":
        report(root)
    else:
        raise ValueError("Expected replay or report")
