"""Grade final read-only responses independently of code location or stack."""
import json
from oracle import expected


def unique(pairs):
    """Reject duplicate object keys instead of accepting a later corrected field."""
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key")
    return obj


def score(stage, text):
    """Keep malformed responses distinct and count abstained items as unanswered."""
    key = expected(stage)
    try:
        answer = json.loads(text, object_pairs_hook=unique)
        if not isinstance(answer, dict) or set(answer) != set(key) | {"confidence"}:
            raise ValueError("Wrong fields")
        confidence = answer.pop("confidence")
        if type(confidence) is not int or not 0 <= confidence <= 100:
            raise ValueError("Invalid confidence")
        for name, value in answer.items():
            if value is None:
                continue
            if not isinstance(value, list):
                raise ValueError(name)
            if name in "abcdefg":
                if not all(v is None or isinstance(v, str) for v in value):
                    raise ValueError(name)
            else:
                allowed = {f"P{i}" for i in range(1, 11)} if name == "impact" else set("ABCDEFGH")
                if any(not isinstance(v, str) or v not in allowed for v in value):
                    raise ValueError(name)
                if len(value) != len(set(value)):
                    raise ValueError(name)
    except ValueError:
        return dict(kind="malformed")
    predicted = set(answer["impact"] or [])
    truth = set(key["impact"])
    exact = {k: answer[k] is not None and (answer[k] == v if k in "abcdefg" else set(answer[k]) == set(v))
             for k, v in key.items()}
    return dict(kind="scored", correct=exact, confidence=confidence,
                abstained=[k for k, v in answer.items() if v is None],
                truePositive=len(truth & predicted), falsePositive=len(predicted - truth),
                falseNegative=len(truth - predicted))
