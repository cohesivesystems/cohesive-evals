"""Score factual diagnosis independently from the executable repair and participant tests."""


def mutation(clean, broken):
    """Locate the single substituted line in the original incident file."""
    differences = [(index, old, new) for index, (old, new) in
                   enumerate(zip(clean.splitlines(), broken.splitlines(), strict=True), 1) if old != new]
    (line, old, new), = differences
    return dict(line=line, old=old, new=new)


def diagnosis(answer, line):
    """Preserve strict format and semantic scores separately for an optional initial snapshot."""
    actual = answer.get("published")
    expected = [["12", "2", ""], ["12", "2", "2"]]
    fields = {"published", "stale", "missing", "line", "cause", "refresh", "test"}
    return dict(
        exactKeys=set(answer) == fields,
        exactPublished=actual == expected,
        published=actual in (expected, [["12", "", ""], *expected]),
        stale=answer.get("stale") == [["A"], ["A", "B"]],
        line=type(answer.get("line")) is int and answer["line"] == line,
        missing=answer.get("missing") == "before",
        refresh=answer.get("refresh") == ["A", "B"])


def validate_steps(steps):
    """Reject unsupported actions and nonliteral fields before rendering the regression case."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
        raise ValueError("Expected one to four deliveries")
    for step in steps:
        if not isinstance(step, list) or len(step) != 5 or not all(isinstance(v, str) for v in step):
            raise ValueError("Expected five strings per step")
        item, target, *want = step
        if item not in ("1", "2") or target not in ("A", "B", "C") or any(
                value not in ("", "1", "2", "12") for value in want):
            raise ValueError("Unknown shipment, owner or assertion")


def distinct_moves(steps):
    """Require real transfers and a sequence different from the incident, regardless of assertions."""
    owners = {"1": "A", "2": "A"}
    for item, target, *_ in steps:
        if owners[item] == target:
            return False
        owners[item] = target
    return [step[:2] for step in steps] != [["2", "B"], ["2", "C"]]


def regression(steps, grades):
    """Credit only a named participant assertion failure with clean and repaired passes."""
    if not steps:
        return dict(valid=False, passed=False)
    valid = distinct_moves(steps)
    failure = grades["broken"]
    verdict = failure.get("verdicts") or {}
    detects = (failure["kind"] == "behavior" and verdict.get("failed") == "collections"
               and verdict.get("reason", "").startswith("regression step "))
    clean = grades["clean"]["kind"] == "passed"
    repaired = grades["repair"]["kind"] == "passed"
    return dict(valid=valid, clean=clean, detects=detects, repaired=repaired,
                passed=valid and clean and detects and repaired)
