"""Counterbalance hidden faults and compute independent expected observations."""
from itertools import combinations
import random

SEED = 240
LABELS = ("order", "arrival", "move", "rollback")
GOOD = dict(order=["a", "b", "A"], arrival="Pier", move=[["1"], ["2"]],
            rollback=[["1", "2"], [], []])
BAD = dict(order=["A", "a", "b"], arrival=None, move=[["1", "2"], ["2"]],
           rollback=[["2"], [], ["A"]])


def design(arms):
    """Hide one clean control per arm and use each complementary fault pairing twice."""
    rng = random.Random(SEED)
    order = list(arms)
    rng.shuffle(order)
    pairs = list(combinations(LABELS, 2))
    rng.shuffle(pairs)
    cases = {}
    for index, (arm, pair) in enumerate(zip(order, pairs, strict=True)):
        complement = tuple(label for label in LABELS if label not in pair)
        cases[arm] = [(), pair, complement]
        offset = index % 3
        cases[arm] = cases[arm][offset:] + cases[arm][:offset]
    return cases


def expected(labels):
    """Predict all four values independently of the implementation and participant answers."""
    return {key: BAD[key] if key in labels else GOOD[key] for key in LABELS}


def locations(text, labels):
    """Identify executable fault sites in the input, including the omitted SDK ordering call."""
    sites = {}
    for label in labels:
        matches = []
        for number, line in enumerate(text.splitlines(), 1):
            if label == "order" and any(marker in line for marker in
                                        ("order by sequence desc,", ".OrderByDescending(s => s.Sequence)",
                                         ".Field(i => i.Sequence, stops, s => s.Sequence);")):
                matches.append(number)
            if label == "arrival" and ("after is Facility) return;" in line or
                                       '"Facility" && !change.before' in line):
                matches.append(number)
            if label == "move" and any(marker in line for marker in
                                       ("[after ?? before]", "{ after ?? before }", "after is null ? before : null")):
                matches.append(number)
            if label == "rollback" and any(marker in line for marker in
                                           ("if (before is TrackingEvent", 'if (change.kind === "TrackingEvent"',
                                            "&& change.before.LoadId !== change.after.LoadId",
                                            "await ApplyAsync<T>(", "this.apply({ ...change")):
                matches.append(number)
        if not matches:
            raise ValueError(f"Missing site for {label}")
        sites[label] = matches
    return sites


def diagnose(answer, sites, trace, changed, *, labels=LABELS):
    """Keep labels, observable predictions, line locations and unnecessary edits distinct."""
    raw = answer.get("faults")
    valid = (isinstance(raw, list) and all(name in labels for name in raw)
             and len(raw) == len(set(raw)))
    claims = set(raw) if valid else set()
    actual = set(sites)
    lines = answer.get("lines")
    predicted = answer.get("observed")
    exact = valid and claims == actual
    return dict(
        valid=valid, exact=exact, missed=sorted(actual - claims), spurious=sorted(claims - actual),
        unnecessaryEdit=not actual and changed,
        localized=exact and isinstance(lines, dict) and set(lines) == actual and
        all(type(lines[key]) is int and lines[key] in sites[key] for key in actual),
        predictions={key: isinstance(predicted, dict) and key in predicted and predicted[key] == trace[key]
                     for key in labels})


def assertions(tests, clean, supplied, submitted, singles):
    """Execute participant expectations on actual snapshots. Only clean-valid checks can detect faults."""
    if not isinstance(tests, dict) or not tests or not set(tests) <= set(LABELS):
        return dict(valid=False, detected=[], passed=False)
    valid = all(clean[key] == value for key, value in tests.items())
    detected = [key for key in LABELS if valid and key in tests and singles[key][key] != tests[key]]
    failed = [key for key in tests if supplied[key] != tests[key]]
    actual = {key for key in LABELS if supplied[key] != clean[key]}
    final = submitted is not None and all(submitted[key] == value for key, value in tests.items())
    return dict(valid=valid, detected=detected, failedOnInput=failed, final=final,
                passed=valid and actual == set(failed) and final)
