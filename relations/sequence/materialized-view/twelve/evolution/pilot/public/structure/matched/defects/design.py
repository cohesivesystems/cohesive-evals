"""Score diagnosis before edits separately from the subsequent hidden database grade."""
import json
from seeds import TARGETS

GOOD = dict(precedence="", identity=["p", "q"], move=["L", "M"], cancellation=["L"])
BAD = dict(precedence="Harbor", identity=["truck", "truck"], move=["M"], cancellation=[])


def observations(kind):
    """One independent business example per symptom with all unaffected controls retained."""
    return {k: BAD[k] if k == kind else v for k, v in GOOD.items()}


def distinct(items):
    """Reject JSON key overwrites in a sealed diagnosis."""
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON key")
    return result


def diagnosis(text, kind, line):
    """Preserve misses, spurious reports, localization and predictions as separate outcomes."""
    try:
        answer = json.loads(text, object_pairs_hook=distinct)
        if not isinstance(answer, dict) or set(answer) != {"faults", "lines", "observed"}:
            raise ValueError("Wrong fields")
        labels, lines, values = answer["faults"], answer["lines"], answer["observed"]
        if (not isinstance(labels, list) or not all(isinstance(s, str) and s in TARGETS for s in labels)
                or len(set(labels)) != len(labels) or not isinstance(lines, dict) or set(lines) != set(labels)
                or any(type(n) is not int or n < 1 for n in lines.values())
                or not isinstance(values, dict) or set(values) != set(TARGETS)
                or any(not isinstance(values[k], list) or not all(isinstance(v, str) for v in values[k])
                       for k in ("identity", "move", "cancellation"))
                or not (values["precedence"] is None or isinstance(values["precedence"], str))):
            raise ValueError("Invalid response")
    except ValueError:
        return dict(status="malformed")
    truth = set() if kind == "clean" else {kind}
    claims = set(labels)
    return dict(status="scored", exact=truth == claims, missed=sorted(truth - claims),
                spurious=sorted(claims - truth), localized=lines.get(kind) == line if truth else None,
                predictions={k: values[k] == v for k, v in observations(kind).items()})
