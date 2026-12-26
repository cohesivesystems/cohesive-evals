"""Keep behavior, architecture, comprehension, effort and edit size on separate scales."""

from collections import Counter
from difflib import SequenceMatcher
from statistics import median

from ..evolution import count
from ..harness.budget import uncached
from .admission import names, natural
from .inputs import fingerprint, inventory, label


def adherence(required, evidence):
    """Count missed, rejected and checker-blocked requirements apart from functional outcomes."""
    names(required, "constraint")
    if set(required) != evidence.keys():
        raise ValueError("Require a verdict for every predeclared constraint")
    statuses = {"satisfied", "omitted", "rejected", "checker-error", "unobserved"}
    for key, check in evidence.items():
        if check["status"] not in statuses:
            raise ValueError(f"Unknown constraint verdict for {key}")
        label(check["evidence"], "constraint evidence")
    counts = Counter(check["status"] for check in evidence.values())
    valid = len(required) - counts["checker-error"] - counts["unobserved"]
    return dict(results=evidence, counts=dict(counts), adherence=count(counts["satisfied"], valid))


def changes(before, after, classification):
    """Measure text edits against a starter. Require an evaluator classification for every edit."""
    old = inventory(before)
    new = inventory(after)
    changed = {f for f in old.keys() | new.keys() if old.get(f) != new.get(f)}
    if changed != classification.keys():
        raise ValueError("Missing or extra change classifications")
    result = {kind: dict(files=[], added=0, removed=0, regions=0)
              for kind in ("production", "tests", "generated", "dependencies")}
    for name in sorted(changed):
        if classification[name] not in result:
            raise ValueError(f"Unknown change class for {name}")
        group = result[classification[name]]
        group["files"].append(name)
        a = (before / name).read_text().splitlines() if name in old else []
        b = (after / name).read_text().splitlines() if name in new else []
        # One region is one maximal unequal block. Blank lines do not add to LOC.
        for operation, i, j, k, end in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if operation != "equal":
                group["regions"] += 1
                group["removed"] += sum(bool(line.strip()) for line in a[i:j])
                group["added"] += sum(bool(line.strip()) for line in b[k:end])
    return result


def review(expected, answers):
    """Score a sealed reviewer response against independently keyed questions and set labels."""
    facts = expected["comprehension"]
    response = answers["comprehension"]
    if response.keys() - facts.keys():
        raise ValueError("Unknown question")
    correct = sum(k in response and fingerprint(response[k]) == fingerprint(v)
                  for k, v in facts.items())
    result = {"comprehension": count(correct, len(facts))}
    for field in ("impact", "diagnoses"):
        names(expected[field], field)
        names(answers[field], field)
        truth, predicted = set(expected[field]), set(answers[field])
        found = len(truth & predicted)
        result[field] = dict(exact=truth == predicted, precision=count(found, len(predicted)),
                             recall=count(found, len(truth)), missed=sorted(truth - predicted),
                             falsePositives=sorted(predicted - truth))
    return result


def spending(attempts):
    """Roll up metered attempts of one arm, retaining failures and unknown costs.

    Each entry pairs a controller's effort report with an independent strict verdict.
    Do not assign a zero cost to an absent receipt or divide by zero completions.
    """
    if not attempts or len({a["trial"] for a in attempts}) != len(attempts):
        raise ValueError("Expected unique attempts")
    receipts = [a["effort"] for a in attempts]
    if len({r["policy"] for r in receipts}) != 1 or len({a["condition"] for a in attempts}) != 1:
        raise ValueError("Separate metering policies and authoring conditions")
    for attempt in attempts:
        label(attempt["trial"], "trial")
        label(attempt["condition"], "condition")
        if attempt["strict"] is not None and type(attempt["strict"]) is not bool:
            raise ValueError("Invalid verdict")
    valid = [a for a in attempts if a["strict"] is not None]
    passed = sum(a["strict"] for a in valid)
    costs = {}
    for key in ("charged", "elapsedMs", "costMicrosUSD", "toolCalls", "feedbackAttempts",
                "uncachedPlusOutput", "cachedInputTokens", "totalTokens"):
        values = []
        for receipt in receipts:
            if key == "uncachedPlusOutput":
                item = uncached(receipt["usage"])
            elif key in {"totalTokens", "cachedInputTokens"}:
                item = receipt["usage"][key]
            else:
                item = receipt.get(key)
            if item is not None:
                values.append(natural(item, key))
        total = sum(values) if len(values) == len(receipts) else None
        costs[key] = dict(observed=len(values), median=median(values) if values else None,
                          total=total, perSuccess=total / passed if passed and total is not None else None)
    return dict(attempts=len(receipts), unscored=len(attempts) - len(valid),
                strict=count(passed, len(valid)), costs=costs)


def escapes(draft, final):
    """Compare hidden verdicts on sealed revisions without credit for a missing observation."""
    if not draft or not final or "raw" not in draft or "raw" not in final:
        return None
    before, after = draft["raw"], final["raw"]
    if before.keys() != after.keys() or draft["task"] != final["task"]:
        raise ValueError("Draft and final use different obligations")
    return dict(
        persisted=sorted(k for k in before if before[k] == after[k] == "fail"),
        introduced=sorted(k for k in before if before[k] == "pass" and after[k] == "fail"),
        repaired=sorted(k for k in before if before[k] == "fail" and after[k] == "pass"),
        indeterminate=sorted(k for k in before if "masked" in (before[k], after[k])),
    )


def defects(previous, final, added, interactions):
    """Find failed checks by role and bound the primary outcome when checks are masked."""
    current = final["raw"]
    if not interactions <= current.keys() or not added <= current.keys():
        raise ValueError("Unknown check in the task definition")
    errors = {key for key, result in current.items() if result == "fail"}
    masked = {key for key, result in current.items() if result == "masked"}
    retained = {key for key, result in previous["raw"].items() if result == "pass"}
    known = bool(errors & (retained | interactions))
    unknown = bool(masked & (retained | interactions))
    return dict(regressions=sorted(errors & retained), failedInteractions=sorted(errors & interactions),
                failedFeatures=sorted((errors & added) - interactions),
                maskedInteractions=sorted(masked & interactions),
                primary=True if known else None if unknown else False)


def outcomes(graph, runs, task, interactions):
    """Summarize a single matched cell. Count correlated failures once per implementation."""
    if not runs or len({r["condition"] for r in runs}) != 1 or len({r["run"] for r in runs}) != len(runs):
        raise ValueError("Expected distinct runs of one condition")
    target = next(t for t in graph["tasks"] if t["id"] == task)
    if target["parent"] is None:
        raise ValueError("A baseline is not an attempted change")
    added = set(target["checks"])
    finals = []
    observed = {}
    for run in runs:
        for i, row in enumerate(run["steps"]):
            if row["task"] == task:
                finals.append(row)
                if row["status"] == "observed":
                    observed[run["run"]] = defects(run["steps"][i - 1], row, added, set(interactions))
    valid = [r for r in finals if r["strict"] is not None]
    confirmed = sum(v["primary"] is True for v in observed.values())
    unknown = len(valid) - sum(v["primary"] is not None for v in observed.values())
    return dict(
        enrolled=len(runs), attempted=len(finals), valid=len(valid), observed=len(observed),
        statuses=dict(Counter(r["status"] for r in finals)),
        strict=count(sum(r["strict"] for r in valid), len(valid)),
        confirmedAmongObserved=count(confirmed, len(observed)),
        lower=count(confirmed, len(valid)), upper=count(confirmed + unknown, len(valid)),
        missingInteractionChecks=sum(bool(v["maskedInteractions"]) for v in observed.values())
        + len(valid) - len(observed),
        regressionFinals=sum(bool(v["regressions"]) for v in observed.values()),
        interactionFinals=sum(bool(v["failedInteractions"]) for v in observed.values()),
        featureFinals=sum(bool(v["failedFeatures"]) for v in observed.values()),
        details=observed,
    )
